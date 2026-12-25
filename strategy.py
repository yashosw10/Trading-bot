import asyncio
import math
from collections import deque
from datetime import datetime, timezone
import sys
import uuid
import joblib

from loguru import logger
from models import TickerData, TradeSignal
import database
import httpx
import quant_bridge
import alt_data

# ─────────────────────────────────────────────
#  Configuration constants  (tweak here only)
# ─────────────────────────────────────────────
# ── Portfolio & Risk Architecture ─────────────────────────────────────────────
# NOTE: All dollar amounts below (BASE_ORDER) are default FALLBACKS only! 
# The actual base_order, max_position_size, and wallet balance are dynamically 
# fetched from the database / CoinDCX API during runtime.
# ─────────────────────────────────────────────────────────────────────────────
BASE_ORDER           = 100.0  # $ for the first buy
VOLUME_MULTIPLIER    = 1.35   # Gentler curve — max Layer 4 = ~$332 per order
MAX_DCA_LAYERS       = 4      # Hard cap — 4 layers keeps max per-coin at ~$995
MAX_CONCURRENT_POS   = 3      # Max symbols in an active DCA stack at once

BB_PERIOD            = 20     # Bollinger Band look-back (in 1-min candles)
BLACK_SWAN_PERIOD    = 12     # 60 s at 5 s polling → 12 ticks
BLACK_SWAN_DROP      = 0.15   # 15 % drop in 60 s triggers blacklist
BLACK_SWAN_MAX       = 3      # Permanent ban after this many events in 24 h

RSI_PERIOD           = 14     # RSI look-back (1-min candles)
RSI_ENTRY_GATE       = 40     # Tightened: enter when RSI < 40
RSI_DCA_SKIP_LOW     = 48     # DCA skip zone: 48–58 (neutral — let position age)
RSI_DCA_SKIP_HIGH    = 58     # (was 40–60 — now narrower, allows more DCA layers)
EMA_PERIOD           = 50     # Trend filter — only buy above this EMA (1-min candles)

GRID_TIGHT           = 0.030  # 3.0 % grid when low volatility
GRID_WIDE            = 0.050  # 5.0 % grid when high volatility
BB_VOLATILITY_THRESH = 0.020  # BBW above this → wide grid

# Take-profit tranches (must sum to 1.0)
TP_TRANCHE_1_PCT     = 0.40   # sell 40 % at 1× grid above avg entry
TP_TRANCHE_2_PCT     = 0.35   # sell 35 % at 2× grid above avg entry

PER_TRADE_STOP_PCT   = 0.08   # Per-symbol stop-loss: exit if price < avg_entry × (1 − this)

REENTRY_COOLDOWN_S   = 120    # 2-min cooldown after any TP or stop-loss exit (was 300s — too slow)
BLACKLIST_TIMEOUT_S  = 7200   # 2-hour soft ban after a flash crash
CANDLE_INTERVAL_S    = 60     # Aggregate 5 s ticks into 1-min candles for indicators
PANIC_SELL_STAGGER_S = 30     # Seconds between each staggered panic-sell order


# ─────────────────────────────────────────────
#  Indicator helpers
# ─────────────────────────────────────────────

def _calc_ema(prices: list[float], period: int) -> float:
    """EMA over a list (oldest → newest). Falls back to SMA if too few points."""
    if not prices:
        return 0.0
    if len(prices) < period:
        return sum(prices) / len(prices)
    k = 2.0 / (period + 1)
    ema = sum(prices[:period]) / period
    for p in prices[period:]:
        ema = p * k + ema * (1 - k)
    return ema


def _calc_rsi(closes: list[float], period: int) -> float:
    """
    Wilder RSI.  Uses simple average for the seed, then applies Wilder smoothing
    for any bars beyond the seed window.  Returns 50.0 (neutral) if not enough data.
    """
    if len(closes) < period + 1:
        return 50.0
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    seed = deltas[:period]
    avg_gain = sum(d for d in seed if d > 0) / period
    avg_loss = sum(-d for d in seed if d < 0) / period
    for d in deltas[period:]:
        gain = d if d > 0 else 0.0
        loss = -d if d < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


# ─────────────────────────────────────────────
#  Candle aggregator
# ─────────────────────────────────────────────

class _CandleAggregator:
    """
    Rolls up raw 5-second price ticks into completed 1-minute candles using
    wall-clock deadlines — no silent gaps if a tick happens to straddle a
    minute boundary.
    """

    def __init__(self):
        self._close    = None
        self._deadline = None

    def feed(self, price: float, ts: datetime) -> float | None:
        """
        Feed one raw tick.  Returns the completed candle's close price when a
        minute boundary is crossed, otherwise None.
        """
        now = ts.timestamp()
        if self._deadline is None:
            self._deadline = now + CANDLE_INTERVAL_S
            self._close = price
            return None
        if now < self._deadline:
            self._close = price
            return None
        # Candle complete
        close = self._close
        self._close    = price
        self._deadline = now + CANDLE_INTERVAL_S
        return close


# ─────────────────────────────────────────────
#  Per-symbol state
# ─────────────────────────────────────────────

class SymbolState:
    """All mutable state for one trading symbol, in one place."""

    def __init__(self):
        # Raw 5 s ticks — used only for black-swan detection
        self.raw_prices: deque = deque(maxlen=BLACK_SWAN_PERIOD)

        # 1-min candle closes — used for all three indicators
        self.candles: deque = deque(maxlen=max(BB_PERIOD, EMA_PERIOD, RSI_PERIOD + 1) + 5)
        self.aggregator = _CandleAggregator()

        # ── Position tracking ──
        self.position_amount: float = 0.0
        self.total_invested: float  = 0.0
        self.dca_layer: int         = 0      # 0 = flat, 1 = base order placed, 2+ = DCA layers
        self.avg_entry: float       = 0.0
        self.last_buy_price: float  = 0.0
        self.entry_grid: float      = 0.0   # grid spacing locked in at the time of the base order
        self.price_high: float      = 0.0   # highest price during position lifetime (MFE)
        self.price_low: float       = 0.0   # lowest price during position lifetime (MAE)
        self.last_trade_ts: float   = 0.0   # timestamp of the last buy or partial sell

        # ── Take-profit tranche flags ──
        self.tp1_done: bool    = False
        self.tp2_done: bool    = False
        self.trail_high: float = 0.0        # highest price seen after TP1; drives trailing stop

        # ── Cooldown / ban ──
        self.reentry_until: float          = 0.0
        self.blacklist_until: float        = 0.0   # 0 = not banned; inf = permanent
        self.flash_crash_count: int        = 0
        self.flash_crash_window_start: float = 0.0
        self.order_pending: bool           = False

    def to_dict(self):
        return {
            "position_amount": self.position_amount,
            "total_invested": self.total_invested,
            "dca_layer": self.dca_layer,
            "avg_entry": self.avg_entry,
            "last_buy_price": self.last_buy_price,
            "entry_grid": self.entry_grid,
            "price_high": self.price_high,
            "price_low": self.price_low,
            "tp1_done": self.tp1_done,
            "tp2_done": self.tp2_done,
            "trail_high": self.trail_high,
            "reentry_until": self.reentry_until,
            "blacklist_until": self.blacklist_until,
            "flash_crash_count": self.flash_crash_count,
            "flash_crash_window_start": self.flash_crash_window_start,
            "last_trade_ts": self.last_trade_ts
        }

    def from_dict(self, data: dict):
        self.position_amount = data.get("position_amount", 0.0)
        self.total_invested = data.get("total_invested", 0.0)
        self.dca_layer = data.get("dca_layer", 0)
        self.avg_entry = data.get("avg_entry", 0.0)
        self.last_buy_price = data.get("last_buy_price", 0.0)
        self.entry_grid = data.get("entry_grid", 0.0)
        self.price_high = data.get("price_high", 0.0)
        self.price_low = data.get("price_low", 0.0)
        self.tp1_done = data.get("tp1_done", False)
        self.tp2_done = data.get("tp2_done", False)
        self.trail_high = data.get("trail_high", 0.0)
        self.reentry_until = data.get("reentry_until", 0.0)
        self.blacklist_until = data.get("blacklist_until", 0.0)
        self.flash_crash_count = data.get("flash_crash_count", 0)
        self.flash_crash_window_start = data.get("flash_crash_window_start", 0.0)
        self.last_trade_ts = data.get("last_trade_ts", 0.0)

# ─────────────────────────────────────────────
#  Strategy engine
# ─────────────────────────────────────────────

class StrategyEngine:
    def _now(self):
        """Injectable clock for event-driven backtesting"""
        if hasattr(self, '_sim_clock'):
            return self._sim_clock
        from datetime import datetime, timezone
        return datetime.now(timezone.utc)

    def __init__(self, data_queue: asyncio.Queue, order_queue: asyncio.Queue, user_id: int):
        self.data_queue    = data_queue
        self.order_queue   = order_queue
        self.fiat_currency = 'USD'
        self.user_id = user_id

        self.states: dict[str, SymbolState] = {}
        self.bot_halted       = False
        self.is_panic_selling = False
        self.starting_balance = 0.0
        self.peak_equity      = 0.0
        self.start_ts         = 0.0
        
        self.macro_regimes: dict[str, dict] = {}
        self.volume_profiles: dict[str, dict] = {}
        
        self.ml_model = None
        self.ml_features = None
        try:
            self.ml_model = joblib.load("models/rf_model.pkl")
            self.ml_features = joblib.load("models/feature_cols.pkl")
            logger.info("Loaded Random Forest ML predictive model.")
        except Exception as e:
            logger.warning(f"Could not load ML model: {e}. Running without ML filters.")

    # ══════════════════════════════════════════
    #  Internal helpers
    # ══════════════════════════════════════════

    async def _persist_state(self, symbol: str):
        state = self.states[symbol]
        import json
        await database.upsert_strategy_state(symbol, json.dumps(state.to_dict()), self.user_id)

    def _active_positions(self) -> int:
        return sum(1 for s in self.states.values() if s.position_amount > 0.000001)

    def _grid_spacing(self, symbol: str, config: dict) -> float:
        """
        Volatility-adjusted grid spacing from 1-min Bollinger Band width.
        TP target also scales: max(base_grid, 0.5 × bb_width) so we don't
        exit too early during high-volatility regimes.
        """
        grid_tight = float(config.get("grid_tight", GRID_TIGHT * 100)) / 100.0
        grid_wide = float(config.get("grid_wide", GRID_WIDE * 100)) / 100.0
        
        if config.get("auto_tune_enabled"):
            regime = self.macro_regimes.get(symbol, {}).get("regime", "bull")
            if regime == "bear":
                grid_tight *= 0.8
                grid_wide *= 0.8
            else:
                grid_tight *= 1.2
                grid_wide *= 1.2
                
            vol_profile = self.volume_profiles.get(symbol, {})
            surge = vol_profile.get("surge", True)
            if not surge:
                grid_tight *= 1.2
                grid_wide *= 1.2
        
        candles = list(self.states[symbol].candles)
        if len(candles) < BB_PERIOD:
            return grid_tight
        recent = candles[-BB_PERIOD:]
        sma = sum(recent) / BB_PERIOD
        if sma == 0:
            return grid_tight
        variance = sum((p - sma) ** 2 for p in recent) / BB_PERIOD
        bb_width = (4 * math.sqrt(variance)) / sma
        base_grid = grid_wide if bb_width > BB_VOLATILITY_THRESH else grid_tight
        return max(base_grid, 0.5 * bb_width)

    def _indicators(self, symbol: str) -> tuple[float, float]:
        """Return (ema, rsi) computed on the 1-min candle history."""
        candles = list(self.states[symbol].candles)
        return _calc_ema(candles, EMA_PERIOD), _calc_rsi(candles, RSI_PERIOD)

    def _passes_entry_gate(self, symbol: str, config: dict) -> tuple[bool, float]:
        """
        Base-order gate:
          • Price must be above the 50-EMA  (confirmed uptrend)
          • RSI must be below RSI_ENTRY_GATE (oversold / quality entry)
        """
        st = self.states[symbol]
        price = st.raw_prices[-1] if st.raw_prices else 0.0
        
        passed = False
        kelly = 0.0
        
        # --- HYBRID C++ QUANT ENGINE OVERRIDE ---
        candles = list(st.candles)
        if len(candles) >= 20:
            quant_data = quant_bridge.get_quant_signal(candles, 20)
            if quant_data["signal"] == "BUY" and quant_data["confidence"] >= 0.60:
                logger.success(
                    f"🚀 [QUANT C++] OVERRIDE {symbol} | "
                    f"Signal: {quant_data['signal']} | Conf: {quant_data['confidence']:.2f} | "
                    f"Z-Score: {quant_data['z_score']:.2f} | Kelly: {quant_data['kelly_fraction']:.3f}"
                )
                passed = True
                kelly = quant_data["kelly_fraction"]
        # ----------------------------------------
        
        if not passed:
            ema, rsi = self._indicators(symbol)
            
            rsi_entry_gate = float(config.get("rsi_entry_gate", RSI_ENTRY_GATE))
            if config.get("auto_tune_enabled"):
                regime = self.macro_regimes.get(symbol, {}).get("regime", "bull")
                rsi_entry_gate = 30.0 if regime == "bear" else 55.0
                
                vol_profile = self.volume_profiles.get(symbol, {})
                surge = vol_profile.get("surge", True)
                if not surge:
                    rsi_entry_gate -= 10.0
            
            if price > ema and rsi < rsi_entry_gate:
                passed = True
                kelly = 0.0
                
        if not passed:
            return False, 0.0
            
        # --- PHASE 5: ALTERNATIVE DATA (FEAR & GREED) ---
        fng = alt_data.get_fear_and_greed_index()
        if fng.get("classification") == "Extreme Greed":
            logger.warning(f"{symbol}: Vetoing entry due to Extreme Greed macro sentiment (F&G: {fng.get('value')})")
            return False, 0.0
            
        # --- PHASE 5: ML PREDICTIVE FILTER ---
        if self.ml_model and len(st.raw_prices) >= 30:
            try:
                # These analytics packages have a large import graph (including
                # numba). Load them only when ML features are actually evaluated.
                import pandas as pd
                import pandas_ta as ta
                df = pd.DataFrame([{"close": p} for p in list(st.raw_prices)[-30:]])
                df['rsi'] = df.ta.rsi(length=14)
                df['macd'] = df.ta.macd(fast=12, slow=26, signal=9)['MACD_12_26_9']
                
                rolling_mean = df['close'].rolling(window=20).mean()
                rolling_std = df['close'].rolling(window=20).std()
                df['z_score'] = (df['close'] - rolling_mean) / rolling_std
                
                latest = df.iloc[-1]
                
                if not pd.isna(latest['rsi']) and not pd.isna(latest['macd']) and not pd.isna(latest['z_score']):
                    features = pd.DataFrame([{
                        'rsi': latest['rsi'],
                        'macd': latest['macd'],
                        'z_score': latest['z_score']
                    }])
                    
                    probs = self.ml_model.predict_proba(features)[0]
                    prob_success = probs[1]
                    
                    if prob_success < 0.50:
                        logger.info(f"{symbol}: 🤖 ML VETO! Success probability: {prob_success:.1%} < 50%")
                        return False, 0.0
                    else:
                        logger.success(f"{symbol}: 🤖 ML APPROVED! Success probability: {prob_success:.1%}")
            except Exception as e:
                logger.error(f"ML Inference failed: {e}")
                
        return True, kelly

    def _passes_dca_gate(self, symbol: str, config: dict) -> bool:
        """
        DCA layer gate:
          • Only add when RSI < 40 (deep oversold) OR RSI > 60 (strong momentum)
          • Skip the 40–60 neutral zone — let the position age instead.
        """
        _, rsi = self._indicators(symbol)
        
        dca_skip_low = RSI_DCA_SKIP_LOW
        dca_skip_high = RSI_DCA_SKIP_HIGH
        
        if config.get("auto_tune_enabled"):
            regime = self.macro_regimes.get(symbol, {}).get("regime", "bull")
            if regime == "bear":
                dca_skip_low = 30
                dca_skip_high = 70
            else:
                dca_skip_low = 45
                dca_skip_high = 55
                
            vol_profile = self.volume_profiles.get(symbol, {})
            surge = vol_profile.get("surge", True)
            if not surge:
                dca_skip_low -= 10.0

        passes = rsi < dca_skip_low or rsi > dca_skip_high
        if not passes:
            logger.debug(f"{symbol}: DCA RSI gate FAIL  RSI={rsi:.1f} (neutral zone)")
        return passes

    async def _place_buy(self, symbol: str, amount_fiat: float,
                         price: float, ticker: TickerData, label: str):
        if symbol not in self.states:
            self.states[symbol] = SymbolState()
        st = self.states[symbol]
        if st.order_pending:
            logger.warning(f"BUY {symbol} rejected: order already pending")
            return
        st.order_pending = True
        amount_crypto = amount_fiat / price
        logger.info(f"BUY  {symbol} | {label} | ${amount_fiat:.2f} @ {price:.4f}")
        await self.order_queue.put((
            TradeSignal(symbol=symbol, side='buy',
                        fiat_currency=self.fiat_currency, amount=amount_crypto),
            ticker
        ))

    async def _place_sell(self, symbol: str, amount_crypto: float,
                          price: float, ticker: TickerData, label: str):
        if amount_crypto <= 0:
            return
            
        if symbol not in self.states:
            self.states[symbol] = SymbolState()
        st = self.states[symbol]
        if st.order_pending:
            logger.warning(f"SELL {symbol} rejected: order already pending")
            return
        st.order_pending = True
        mfe = (st.price_high - st.avg_entry) / st.avg_entry * 100 if st.avg_entry > 0 else 0.0
        mae = (st.avg_entry - st.price_low) / st.avg_entry * 100 if st.avg_entry > 0 else 0.0

        logger.info(f"SELL {symbol} | {label} | {amount_crypto:.6f} @ {price:.4f} (MFE: {mfe:.2f}%, MAE: {mae:.2f}%)")
        await self.order_queue.put((
            TradeSignal(symbol=symbol, side='sell',
                        fiat_currency=self.fiat_currency, amount=amount_crypto,
                        mfe=mfe, mae=mae),
            ticker
        ))

    async def on_order_completed(self, symbol: str, side: str, amount: float,
                                price: float, is_success: bool, label: str = ""):
        st = self.states.get(symbol)
        if not st:
            return
            
        st.order_pending = False
        
        if not is_success:
            logger.error(f"{symbol}: Trade execution failed or was rejected ({label}). State unmutated.")
            return

        if side == 'buy':
            st.last_buy_price = price
            if st.dca_layer == 0:
                st.price_high = price
                st.price_low = price
                # We expect _grid_spacing to be set before calling on_order_completed,
                # so we don't recalculate it here to avoid needing config.
                # It is already locked in via st.entry_grid = grid in the main loop.
            else:
                st.price_high = max(st.price_high, price)
                st.price_low = min(st.price_low, price)
                
            st.dca_layer += 1
            st.trail_high = max(st.trail_high, price)
            st.last_trade_ts = self._now().timestamp()
            await self._persist_state(symbol)

        elif side == 'sell':
            st.last_trade_ts = self._now().timestamp()
            if label in ["STOP-LOSS", "FLASH CRASH EXIT", "PANIC SELL", "FULL EXIT"]:
                self._reset_position(symbol, cooldown=True)
            else:
                await self._persist_state(symbol)

    def _reset_position(self, symbol: str, cooldown: bool = True):
        st = self.states[symbol]
        st.dca_layer       = 0
        st.avg_entry       = 0.0
        st.last_buy_price  = 0.0
        st.entry_grid      = 0.0
        st.tp1_done        = False
        st.tp2_done        = False
        st.trail_high      = 0.0
        st.price_high      = 0.0
        st.price_low       = 0.0
        st.last_trade_ts   = 0.0
        if cooldown:
            st.reentry_until = self._now().timestamp() + REENTRY_COOLDOWN_S
            logger.info(f"{symbol}: {REENTRY_COOLDOWN_S}s re-entry cooldown started.")
        asyncio.create_task(self._persist_state(symbol))

    async def _staggered_panic_sell(self):
        """
        Close all open positions across both paper and live modes.
        Each sell is staggered by PANIC_SELL_STAGGER_S to reduce slippage.
        """
        self.is_panic_selling = True
        config = await database.get_bot_config(self.user_id)
        active_mode = config.get("mode", "paper")
        
        positions = await database.get_all_positions(self.user_id, mode=active_mode)
        for pos in positions:
            sym = pos['symbol']
            amount = pos['amount']
            
            # Grab current price from active state if available, else fallback to avg price
            st = self.states.get(sym)
            price = st.raw_prices[-1] if st and st.raw_prices else pos['average_price_usd']
            
            logger.critical(f"PANIC SELL {sym} ({active_mode.upper()}) | {amount:.6f} @ {price:.4f}")
            usd_to_inr = await database.get_fx_rate("INR")
            usd_to_eur = await database.get_fx_rate("EUR")
            
            fake_ticker = TickerData(
                symbol=sym, price_usd=price,
                price_inr=price * usd_to_inr, price_eur=price * usd_to_eur, price_change_percent=0,
                timestamp=self._now()
            )
            
            mfe = (st.price_high - st.avg_entry) / st.avg_entry * 100 if st and st.avg_entry > 0 else 0.0
            mae = (st.avg_entry - st.price_low) / st.avg_entry * 100 if st and st.avg_entry > 0 else 0.0
            
            await self.order_queue.put((
                TradeSignal(symbol=sym, side='sell',
                            fiat_currency=self.fiat_currency, amount=amount,
                            mfe=mfe, mae=mae, mode_override=active_mode),
                fake_ticker
            ))
            if st:
                st.position_amount = 0.0
                st.total_invested  = 0.0
                await self._persist_state(sym)
            await asyncio.sleep(PANIC_SELL_STAGGER_S)
        self.is_panic_selling = False

    # ══════════════════════════════════════════
    #  Main event loop
    # ══════════════════════════════════════════
    async def _sync_starting_balance(self, active_mode: str):
        """Fetches the current wallet balance to establish the daily baseline."""
        self.starting_balance = await database.get_balance(self.fiat_currency, self.user_id, mode=active_mode)
        if active_mode == "live":
            try:
                from exchange import CoinDCXClient
                config = await database.get_bot_config(self.user_id)
                client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
                live_balances = await client.get_balances()
                if isinstance(live_balances, list):
                    for b in live_balances:
                        currency = b.get("currency")
                        b_amt = float(b.get("balance", 0.0))
                        if currency in ["USDT", "INR", "EUR"]:
                            cur = "USD" if currency == "USDT" else currency
                            await database.set_balance(cur, b_amt, self.user_id, mode="live")
                            if cur == self.fiat_currency:
                                self.starting_balance = b_amt
            except httpx.HTTPError as e:
                logger.exception(f"Failed to fetch live starting balance due to network or API error: {e}")
            except Exception as e:
                logger.error(f"Failed to fetch live starting balance: {e}")

    async def _update_macro_regimes(self, symbols: list[str]):
        """Fetch 1D candles and determine Bull/Bear regime for each symbol using 70D SMA (10 weeks)."""
        async with httpx.AsyncClient() as client:
            for symbol in symbols:
                try:
                    market = f"B-{symbol.replace('/', '_')}"
                    res = await client.get(
                        "https://public.coindcx.com/market_data/candles",
                        params={"pair": market, "interval": "1d", "limit": 70},
                        timeout=5.0
                    )
                    if res.status_code == 200:
                        data = res.json()
                        if len(data) >= 70:
                            closes = [float(candle["close"]) for candle in data[:70]]
                            sma_70d = sum(closes) / 70.0
                            current_price = closes[0]
                            regime = "bull" if current_price > sma_70d else "bear"
                            self.macro_regimes[symbol] = {
                                "regime": regime,
                                "price": current_price,
                                "sma_70d": sma_70d,
                                "updated_at": self._now().isoformat()
                            }
                            logger.info(f"{symbol} Macro Regime updated to: {regime.upper()} (Price: {current_price:.2f}, 70D SMA: {sma_70d:.2f})")
                        else:
                            self.macro_regimes[symbol] = {
                                "regime": "bull",
                                "price": 0.0,
                                "sma_70d": 0.0,
                                "updated_at": self._now().isoformat()
                            }
                except Exception as e:
                    logger.error(f"Error fetching macro regime for {symbol}: {e}")

    async def _update_volume_profiles(self, symbols: list[str]):
        """Fetch 5m candles and detect volume capitulation surges."""
        if isinstance(symbols, str):
            symbols = [s.strip() for s in symbols.split(",") if s.strip()]
            
        async with httpx.AsyncClient() as client:
            for symbol in symbols:
                try:
                    market = f"B-{symbol.replace('/', '_')}"
                    res = await client.get(
                        "https://public.coindcx.com/market_data/candles",
                        params={"pair": market, "interval": "5m", "limit": 20},
                        timeout=5.0
                    )
                    if res.status_code == 200:
                        data = res.json()
                        if len(data) >= 10:
                            volumes = [float(candle.get("volume", 0)) for candle in data]
                            avg_vol = sum(volumes[1:]) / (len(volumes) - 1)
                            current_vol = volumes[0] + volumes[1]
                            surge = current_vol > (avg_vol * 2 * 1.5)
                            
                            self.volume_profiles[symbol] = {
                                "surge": surge,
                                "avg_vol": avg_vol,
                                "current_vol": current_vol,
                                "updated_at": self._now().isoformat()
                            }
                        else:
                            self.volume_profiles[symbol] = {"surge": True, "avg_vol": 0, "current_vol": 0}
                except Exception as e:
                    logger.error(f"Error fetching volume profile for {symbol}: {e}")

    async def start(self, shutdown_event: asyncio.Event):
        logger.info("Starting Volatility-Adjusted DCA Hybrid Engine (v3 — merged)...")

        config = await database.get_bot_config(self.user_id)
        active_mode = config.get("mode", "paper")
        
        await self._sync_starting_balance(active_mode)
        
        global_kill_pct = config.get("daily_loss_limit", 15.0) / 100.0
        
        logger.info(
            f"Starting balance ({active_mode.upper()}) : ${self.starting_balance:.2f}  |  "
            f"Global kill switch : −{global_kill_pct*100:.0f}%  "
            f"(−${self.starting_balance * global_kill_pct:.2f})  |  "
            f"Per-trade SL : −{PER_TRADE_STOP_PCT*100:.0f}%"
        )

        self.peak_equity = self.starting_balance
        self.start_ts = self._now().timestamp()
        self.last_balance_reset_day = self._now().date()

        # ── Hydrate all SymbolStates on boot ──────────────────────────
        import json
        saved_states = await database.get_all_strategy_states(self.user_id)
        for sym, st_json in saved_states.items():
            state = SymbolState()
            try:
                state.from_dict(json.loads(st_json))
                self.states[sym] = state
                logger.info(f"Hydrated persistent state for {sym} on boot")
            except Exception as e:
                logger.exception(f"Failed to hydrate state for {sym}: {e}")

        async def _macro_loop():
            while not shutdown_event.is_set():
                try:
                    config = await database.get_bot_config(self.user_id)
                    if config.get("auto_tune_enabled"):
                        symbols = config.get("symbols", [])
                        await self._update_macro_regimes(symbols)
                except Exception as e:
                    logger.error(f"Macro loop error: {e}")
                await asyncio.sleep(3600)  # Every hour
                
        async def _volume_loop():
            while not shutdown_event.is_set():
                try:
                    config = await database.get_bot_config(self.user_id)
                    if config.get("auto_tune_enabled"):
                        symbols = config.get("symbols", [])
                        await self._update_volume_profiles(symbols)
                except Exception as e:
                    logger.error(f"Volume loop error: {e}")
                await asyncio.sleep(60)

        macro_task = asyncio.create_task(_macro_loop())
        vol_task = asyncio.create_task(_volume_loop())

        while not shutdown_event.is_set():
            try:
                now_utc = self._now()
                if now_utc.date() > self.last_balance_reset_day:
                    config = await database.get_bot_config(self.user_id)
                    active_mode = config.get("mode", "paper")
                    logger.info(f"Rolling 24h UTC window reset: updating starting_balance and peak_equity for {now_utc.date()}.")
                    await self._sync_starting_balance(active_mode)
                    self.peak_equity = self.starting_balance
                    self.last_balance_reset_day = now_utc.date()

                config = await database.get_bot_config(self.user_id)
                global_kill_pct = config.get("daily_loss_limit", 15.0) / 100.0
                is_paused = config.get("is_paused", False)
                
                # Dynamic parameters
                base_order = float(config.get("base_order", BASE_ORDER))
                volume_multiplier = float(config.get("volume_multiplier", VOLUME_MULTIPLIER))
                per_trade_stop_pct = float(config.get("per_trade_stop_pct", PER_TRADE_STOP_PCT * 100)) / 100.0
                max_dca_layers = int(config.get("max_dca_layers", MAX_DCA_LAYERS))
                max_position_size = float(config.get("max_position_size", 500.0))
                
                ticker: TickerData = await asyncio.wait_for(
                    self.data_queue.get(), timeout=1.0
                )

                if self.bot_halted:
                    self.data_queue.task_done()
                    continue

                symbol  = ticker.symbol
                price   = ticker.price_usd
                self._sim_clock = ticker.timestamp  # Sync internal clock to event stream
                now_ts  = self._now().timestamp()

                # ── Initialise state for new symbol ───────────────────
                if symbol not in self.states:
                    self.states[symbol] = SymbolState()
                st = self.states[symbol]

                # ── True DB State Sync ────────────────────────────────
                pos = await database.get_position(symbol, self.user_id, mode=active_mode)
                if pos:
                    st.position_amount = pos['amount']
                    st.avg_entry = pos['average_price_usd']
                    st.total_invested = st.position_amount * st.avg_entry
                else:
                    st.position_amount = 0.0
                    st.avg_entry = 0.0
                    st.total_invested = 0.0

                # ── Fix for dangling dca_layer from manual sells ──────
                if st.position_amount <= 0.000001 and st.dca_layer > 0:
                    self._reset_position(symbol, cooldown=False)

                # ── Feed raw tick ─────────────────────────────────────
                st.raw_prices.append(price)

                if st.dca_layer > 0:
                    st.price_high = max(st.price_high, price)
                    st.price_low = min(st.price_low, price)

                # ── Aggregate raw tick → 1-min candle ─────────────────
                candle_close = st.aggregator.feed(price, ticker.timestamp)
                if candle_close is not None:
                    st.candles.append(candle_close)

                # ════════════════════════════════════════════════════
                #  RISK LAYER 1 — Black-swan circuit breaker
                # ════════════════════════════════════════════════════
                if len(st.raw_prices) == st.raw_prices.maxlen:
                    max_60s = max(st.raw_prices)
                    if price < max_60s * (1 - BLACK_SWAN_DROP):
                        if now_ts - st.flash_crash_window_start > 86400:
                            st.flash_crash_count = 0
                            st.flash_crash_window_start = now_ts
                        st.flash_crash_count += 1

                        logger.critical(
                            f"FLASH CRASH {symbol} | drop >{BLACK_SWAN_DROP*100:.0f}% "
                            f"in 60s | event #{st.flash_crash_count} today"
                        )

                        if st.flash_crash_count >= BLACK_SWAN_MAX:
                            st.blacklist_until = float('inf')
                            logger.critical(f"{symbol}: permanently blacklisted (3 crashes today).")
                        else:
                            st.blacklist_until = now_ts + BLACKLIST_TIMEOUT_S
                            logger.warning(f"{symbol}: soft-banned for {BLACKLIST_TIMEOUT_S // 3600}h.")

                        await self._persist_state(symbol)

                        if st.position_amount > 0:
                            await self._place_sell(symbol, st.position_amount, price, ticker, "FLASH CRASH EXIT")
                            self._reset_position(symbol, cooldown=False)

                        self.data_queue.task_done()
                        continue

                # Honour active ban
                if st.blacklist_until > now_ts:
                    self.data_queue.task_done()
                    continue

                # Guard against in-flight pending order
                if st.order_pending:
                    logger.debug(f"{symbol}: Order pending in-flight — skipping signal evaluation")
                    self.data_queue.task_done()
                    continue

                # ════════════════════════════════════════════════════
                #  RISK LAYER 2 — Global kill switch  (−15 % of wallet)
                #  Closes all positions sorted worst-first, 30 s apart.
                # ════════════════════════════════════════════════════
                total_unrealized = sum(
                    s.position_amount * s.raw_prices[-1] - s.total_invested
                    for s in self.states.values()
                    if s.total_invested > 0 and s.raw_prices
                )
                if (self.starting_balance > 0 and
                        total_unrealized <= -(self.starting_balance * global_kill_pct)):
                    logger.critical(
                        f"GLOBAL KILL SWITCH | unrealized PnL ${total_unrealized:.2f} | "
                        f"limit -{global_kill_pct*100:.1f}% | halting bot and panic-selling (worst first)."
                    )
                    self.bot_halted = True
                    asyncio.create_task(self._staggered_panic_sell())
                    self.data_queue.task_done()
                    continue

                # ════════════════════════════════════════════════════
                #  RISK LAYER 2B — Max Drawdown from Peak Equity
                # ════════════════════════════════════════════════════
                max_drawdown_pct = config.get("max_drawdown_pct", 15.0) / 100.0
                active_mode = config.get("mode", "paper")
                session_pnl = await database.get_session_pnl(self.fiat_currency, self.start_ts, self.user_id, mode=active_mode)
                
                # Equity generated by the bot, ignoring external deposits/withdrawals
                current_equity = self.starting_balance + session_pnl + total_unrealized
                
                if current_equity > self.peak_equity:
                    self.peak_equity = current_equity
                
                if self.peak_equity > 0:
                    drawdown = (self.peak_equity - current_equity) / self.peak_equity
                    if drawdown >= max_drawdown_pct:
                        logger.critical(
                            f"MAX DRAWDOWN HIT | Peak Equity ${self.peak_equity:.2f} | "
                            f"Current Equity ${current_equity:.2f} | "
                            f"Drawdown {drawdown*100:.1f}% >= Limit {max_drawdown_pct*100:.1f}% | "
                            f"halting bot and panic-selling."
                        )
                        self.bot_halted = True
                        asyncio.create_task(self._staggered_panic_sell())
                        self.data_queue.task_done()
                        continue

                # ════════════════════════════════════════════════════
                #  RISK LAYER 3 — Per-symbol stop-loss  (−8 % from avg entry)
                # ════════════════════════════════════════════════════
                if (st.dca_layer > 0 and st.avg_entry > 0 and
                        price < st.avg_entry * (1 - per_trade_stop_pct)):
                    logger.warning(
                        f"STOP LOSS {symbol} | drop >{per_trade_stop_pct*100:.0f}% from avg entry | "
                        f"stop {st.avg_entry * (1 - per_trade_stop_pct):.4f}"
                    )
                    await self._place_sell(symbol, st.position_amount, price, ticker, "STOP-LOSS")
                    self._reset_position(symbol, cooldown=True)
                    self.data_queue.task_done()
                    continue

                # ── Re-entry cooldown gate ────────────────────────────
                if st.dca_layer == 0 and now_ts < st.reentry_until:
                    self.data_queue.task_done()
                    continue

                # ── Need BB_PERIOD candles before we can trade ────────
                if len(st.candles) < BB_PERIOD:
                    self.data_queue.task_done()
                    continue

                grid = self._grid_spacing(symbol, config)

                # ════════════════════════════════════════════════════
                #  EXECUTION — Base order
                #  Entry gates: concurrent cap · EMA trend · RSI oversold
                # ════════════════════════════════════════════════════
                if st.dca_layer == 0:
                    if is_paused:
                        self.data_queue.task_done()
                        continue
                    
                    max_open_positions = int(config.get("max_open_positions", MAX_CONCURRENT_POS))
                    if self._active_positions() >= max_open_positions:
                        self.data_queue.task_done()
                        continue
                    passes, kelly_fraction = self._passes_entry_gate(symbol, config)
                    if not passes:
                        self.data_queue.task_done()
                        continue

                    if kelly_fraction > 0.0:
                        amount_fiat = self.starting_balance * kelly_fraction
                        logger.info(f"📐 [KELLY SIZING] {symbol} allocation: {kelly_fraction*100:.1f}% of ${self.starting_balance:.2f} = ${amount_fiat:.2f}")
                    else:
                        amount_fiat = base_order

                    amount_fiat = min(amount_fiat, max_position_size)
                    if amount_fiat > 0:
                        st.entry_grid = grid   # lock grid at entry for all TP maths
                        await self._place_buy(symbol, amount_fiat, price, ticker, "Base Order")

                # ════════════════════════════════════════════════════
                #  EXECUTION — DCA layers  (hard-capped at MAX_DCA_LAYERS)
                #  DCA RSI gate: skip the 40–60 neutral zone
                # ════════════════════════════════════════════════════
                elif (st.tp1_done is False and
                      price < st.last_buy_price * (1 - grid)):
                    if st.dca_layer >= max_dca_layers:
                        logger.warning(f"{symbol}: DCA cap ({max_dca_layers}) reached — holding.")
                    elif self._passes_dca_gate(symbol, config):
                        n = st.dca_layer
                        amount_fiat = base_order * (volume_multiplier ** n)
                        remaining_capacity = max_position_size - st.total_invested
                        
                        if remaining_capacity <= 0:
                            logger.warning(f"{symbol}: Max position size ({max_position_size}) reached — holding.")
                        else:
                            amount_fiat = min(amount_fiat, remaining_capacity)
                            await self._place_buy(symbol, amount_fiat, price, ticker, f"DCA Layer {n + 1}")

                # ════════════════════════════════════════════════════
                #  EXECUTION — Take-profit tranches
                #
                #  Tranche 1 (40 %) — 1× grid above avg entry
                #  Tranche 2 (35 %) — 2× grid above avg entry
                #  Tranche 3 (25 %) — trailing stop: 0.8× grid below trail_high
                #
                #  entry_grid is used (not live grid) so targets don't shift
                #  mid-position if volatility changes after entry.
                # ════════════════════════════════════════════════════
                elif st.dca_layer > 0 and st.avg_entry > 0:
                    g = st.entry_grid
                    hours_stuck = (now_ts - st.last_trade_ts) / 3600.0 if st.last_trade_ts > 0 else 0.0

                    if hours_stuck > 72.0:
                        logger.warning(f"TIME STOP {symbol} | Stuck for >72h | Exiting at market")
                        await self._place_sell(symbol, st.position_amount, price, ticker, "TIME-STOP")
                        self._reset_position(symbol, cooldown=True)
                        self.data_queue.task_done()
                        continue

                    if not st.tp1_done:
                        if hours_stuck > 24.0:
                            decay_factor = min(1.0, (hours_stuck - 24.0) / 48.0)
                            target_multiplier = 1 + (g * (1 - decay_factor)) + (0.002 * decay_factor)
                        else:
                            target_multiplier = 1 + max(0.015, g)

                        if price >= st.avg_entry * target_multiplier:
                            tp_1_pct = float(config.get("tp_tranche_1_pct", TP_TRANCHE_1_PCT * 100)) / 100.0
                            if config.get("auto_tune_enabled"):
                                tp_1_pct = min(1.0, tp_1_pct * (1.5 if self.macro_regimes.get(symbol, {}).get("regime", "bull") == "bear" else 0.5))
                            sell_amt = st.position_amount * tp_1_pct
                            await self._place_sell(symbol, sell_amt, price, ticker, "TP1")
                            st.tp1_done   = True
                            st.trail_high = price

                    elif st.tp1_done and not st.tp2_done and price >= st.avg_entry * (1 + 2 * max(0.015, g)):
                        tp_2_pct = float(config.get("tp_tranche_2_pct", TP_TRANCHE_2_PCT * 100)) / 100.0
                        if config.get("auto_tune_enabled"):
                            tp_2_pct = min(1.0, tp_2_pct * (1.5 if self.macro_regimes.get(symbol, {}).get("regime", "bull") == "bear" else 0.5))
                        sell_amt = st.position_amount * tp_2_pct
                        await self._place_sell(symbol, sell_amt, price, ticker, "TP2")
                        st.tp2_done   = True
                        st.trail_high = max(st.trail_high, price)

                    elif st.tp2_done and st.position_amount > 0:
                        st.trail_high = max(st.trail_high, price)
                        trail_stop    = st.trail_high * (1 - 0.8 * g)
                        if price <= trail_stop:
                            await self._place_sell(symbol, st.position_amount, price, ticker, "TP3 — trailing stop 25%")
                            self._reset_position(symbol, cooldown=True)
                            logger.info(f"{symbol}: full cycle complete.")

                self.data_queue.task_done()

            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.exception(f"Strategy error: {e}")

        macro_task.cancel()
        vol_task.cancel()
        logger.info("Strategy Engine stopped gracefully.")
