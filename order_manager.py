import asyncio
from loguru import logger
from models import TradeSignal, TickerData
import database
import json
import httpx
from datetime import datetime, timezone

class OrderManager:
    def __init__(self, order_queue: asyncio.Queue, broadcast_cb=None, on_order_completed=None, user_id: int = 1):
        self.order_queue = order_queue
        self.broadcast_cb = broadcast_cb
        self.on_order_completed = on_order_completed
        self.user_id = user_id

    async def start(self, shutdown_event: asyncio.Event):
        logger.info("Starting Order Manager...")
        while not shutdown_event.is_set():
            try:
                # Wait for trade signal
                signal, ticker = await asyncio.wait_for(self.order_queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.exception(f"Order Manager queue error: {e}")
                continue

            success = False
            execution_price = 0.0
            fee = 0.0
            pnl_fiat = 0.0
            pnl_percent = 0.0

            try:
                config = await database.get_bot_config(self.user_id)
                mode = signal.mode_override if signal.mode_override else config.get("mode", "paper")
                
                fee_rate = config.get("fee_rate", 0.001)
                slippage_rate = config.get("slippage_rate", 0.0005)
                
                # Fetch correct fiat price
                if signal.fiat_currency == 'USD':
                    base_price = ticker.price_usd
                elif signal.fiat_currency == 'INR':
                    base_price = ticker.price_inr
                else:
                    base_price = ticker.price_eur

                # Calculate initial estimated slippage price
                if signal.side == 'buy':
                    execution_price = base_price * (1 + slippage_rate)
                else:
                    execution_price = base_price * (1 - slippage_rate)

                # Calculate estimated fee
                fee = (execution_price * signal.amount) * fee_rate
                
                # If live mode, place the order on CoinDCX FIRST before DB
                if mode == 'live':
                    from exchange import CoinDCXClient
                    client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
                    
                    # PRE-TRADE SYNC
                    try:
                        live_balances = await asyncio.wait_for(client.get_balances(), timeout=10.0)
                        if isinstance(live_balances, list):
                            for b in live_balances:
                                currency = b.get("currency")
                                b_amt = float(b.get("balance", 0.0))
                                if currency in ["USDT", "INR", "EUR"]:
                                    cur = "USD" if currency == "USDT" else currency
                                    await database.set_balance(cur, b_amt, self.user_id, mode="live")
                    except (asyncio.TimeoutError, httpx.RequestError, httpx.HTTPStatusError) as sync_err:
                        logger.exception(f"Pre-trade balance sync failed: {sync_err}")

                    # Execute market order using USD execution price mapping with a 30s timeout guard
                    try:
                        resp = await asyncio.wait_for(
                            client.place_order(
                                symbol=signal.symbol,
                                side=signal.side,
                                amount=signal.amount,
                                price=execution_price
                            ),
                            timeout=30.0
                        )
                    except asyncio.TimeoutError:
                        logger.error(f"Live order placement timed out after 30s on CoinDCX for {signal.symbol}.")
                        
                        # Active check: Verify balance to see if order phantom-filled
                        order_filled = False
                        try:
                            new_balances = await asyncio.wait_for(client.get_balances(), timeout=10.0)
                            if isinstance(new_balances, list) and isinstance(live_balances, list):
                                base_cur = signal.symbol.split('/')[0]
                                old_bal = next((float(b.get("balance", 0.0)) for b in live_balances if b.get("currency") == base_cur), 0.0)
                                new_bal = next((float(b.get("balance", 0.0)) for b in new_balances if b.get("currency") == base_cur), 0.0)
                                
                                if signal.side == 'buy' and new_bal >= old_bal + (signal.amount * 0.95):
                                    order_filled = True
                                elif signal.side == 'sell' and new_bal <= old_bal - (signal.amount * 0.95):
                                    order_filled = True
                        except Exception as check_err:
                            logger.exception(f"Failed to check order status via balance delta: {check_err}")

                        # PAUSE FIRST
                        await database.update_bot_config({'is_paused': True}, self.user_id)
                        
                        # THEN ALERT
                        try:
                            from utils import send_telegram_alert
                            if order_filled:
                                msg = f"⚠️ WARNING: Live order timed out but APPEARS TO HAVE FILLED on exchange for {signal.symbol}. Bot paused to prevent desync. Manual check required."
                            else:
                                msg = f"CRITICAL: Live order timed out for {signal.symbol}. Order status unknown — please verify manually on the exchange. Bot paused to prevent desync."
                            asyncio.create_task(send_telegram_alert(msg, user_id=self.user_id))
                        except Exception as alert_err:
                            logger.error(f"Failed to send Telegram alert: {alert_err}")

                        resp = None
                    except httpx.RequestError as req_err:
                        logger.error(f"Live order placement network error on CoinDCX for {signal.symbol}: {req_err}")
                        await database.update_bot_config({'is_paused': True}, self.user_id)
                        try:
                            from utils import send_telegram_alert
                            asyncio.create_task(send_telegram_alert(f"CRITICAL: Live order network error for {signal.symbol}. Bot paused. {req_err}", user_id=self.user_id))
                        except Exception as alert_err:
                            logger.error(f"Failed to send Telegram alert: {alert_err}")
                        resp = None
                    except httpx.HTTPStatusError as status_err:
                        status_code = status_err.response.status_code
                        logger.error(f"Live order placement HTTP status error on CoinDCX for {signal.symbol}: HTTP {status_code}")
                        await database.update_bot_config({'is_paused': True}, self.user_id)
                        try:
                            from utils import send_telegram_alert
                            asyncio.create_task(send_telegram_alert(f"CRITICAL: Live order rejected by exchange for {signal.symbol} (HTTP {status_code}). Bot paused.", user_id=self.user_id))
                        except Exception as alert_err:
                            logger.error(f"Failed to send Telegram alert: {alert_err}")
                        resp = None
                    except Exception as ex_err:
                        logger.exception(f"Live order placement unexpected error on CoinDCX for {signal.symbol}: {ex_err}")
                        resp = None

                    if not resp:
                        logger.error(f"Failed to place {mode} order on CoinDCX! Dropping trade to maintain DB sync.")
                        success = False
                    else:
                        if resp.get('price_per_unit'):
                            execution_price = float(resp['price_per_unit'])
                        if resp.get('fee_amount'):
                            fee = float(resp['fee_amount'])
                        if resp.get('total_quantity'):
                            signal.amount = float(resp['total_quantity'])
                        success = True
                else:
                    success = True

                # Recalculate PnL using finalized execution_price and fee
                if success and signal.side == 'sell':
                    pos = await database.get_position(signal.symbol, self.user_id, mode=mode)
                    if pos:
                        avg_price = pos[f'average_price_{signal.fiat_currency.lower()}']
                        if avg_price > 0:
                            cost_basis = avg_price * signal.amount
                            sale_value = execution_price * signal.amount
                            pnl_fiat = sale_value - cost_basis - fee
                            pnl_percent = (pnl_fiat / cost_basis) * 100 if cost_basis > 0 else 0.0

                logger.info(f"Executing {signal.side.upper()} {signal.amount} {signal.symbol} at {execution_price:.2f} {signal.fiat_currency} (Fee: {fee:.2f}, PnL: {pnl_fiat:.2f})")
                
                # If the exchange order succeeded (or paper mode), log it to the database
                if success:
                    success = await database.execute_trade(
                        symbol=signal.symbol,
                        side=signal.side,
                        fiat_currency=signal.fiat_currency,
                        amount=signal.amount,
                        price=execution_price,
                        fee=fee,
                        user_id=self.user_id,
                        pnl_fiat=pnl_fiat,
                        pnl_percent=pnl_percent,
                        mfe=signal.mfe,
                        mae=signal.mae,
                        mode=mode
                    )
                
                if success:
                    balance = await database.get_balance(signal.fiat_currency, self.user_id, mode=mode)
                    logger.success(f"Trade successful! Remaining {signal.fiat_currency} Balance: {balance:.2f}")
                    if self.broadcast_cb:
                        payload = {
                            "type": "trade", 
                            "symbol": signal.symbol, 
                            "side": signal.side, 
                            "amount": signal.amount, 
                            "price": execution_price, 
                            "fee": fee,
                            "fiat_currency": signal.fiat_currency,
                            "pnl_fiat": pnl_fiat,
                            "pnl_percent": pnl_percent,
                            "mfe": signal.mfe,
                            "mae": signal.mae,
                            "timestamp": datetime.now(timezone.utc).isoformat()
                        }
                        asyncio.create_task(self.broadcast_cb(json.dumps(payload)))
                        
                        from utils import send_telegram_alert
                        import html
                        try:
                            if config.get("trade_alerts_enabled", True):
                                msg_side = "🟢 BUY" if signal.side == 'buy' else "🔴 SELL"
                                pnl_str = f"\nPnL: ${pnl_fiat:+.2f}" if signal.side == 'sell' else ""
                                safe_symbol = html.escape(signal.symbol)
                                asyncio.create_task(send_telegram_alert(
                                    f"<b>{msg_side} {safe_symbol}</b>\nPrice: ${execution_price:,.2f}\nQty: {signal.amount}{pnl_str}",
                                    user_id=self.user_id
                                ))

                        except RuntimeError:
                            pass
                else:
                    logger.error("Trade failed (insufficient funds/asset or exchange error).")

            except Exception as e:
                logger.exception(f"Order Manager Error: {e}")
                success = False
                # PAUSE FIRST
                import sqlite3
                if isinstance(e, (sqlite3.Error, ValueError, TypeError, KeyError)):
                    await database.update_bot_config({'is_paused': True}, self.user_id)
                    # THEN ALERT
                    try:
                        from utils import send_telegram_alert
                        asyncio.create_task(send_telegram_alert(f"CRITICAL: Internal database/execution error for {signal.symbol}. Bot paused.", user_id=self.user_id))
                    except Exception as alert_err:
                        logger.error(f"Failed to send Telegram alert: {alert_err}")
            finally:
                if self.on_order_completed:
                    try:
                        res = self.on_order_completed(
                            signal.symbol, signal.side, signal.amount, execution_price, success, getattr(signal, 'label', '')
                        )
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception as cb_err:
                        logger.exception(f"Error in on_order_completed callback: {cb_err}")

                self.order_queue.task_done()

        logger.info("Order Manager stopped gracefully.")
