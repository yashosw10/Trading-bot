# Multi-Tenant Algorithmic Crypto Trading Bot — Interview Preparation Guide

This document summarizes the architecture, algorithms, security model, engineering trade-offs, and likely interview questions for the **Trading-Bot** project (`E:\Trading-bot`).

---

## 1. Elevator Pitch (30-Second Summary)

> "I built a **multi-tenant, full-stack algorithmic cryptocurrency trading platform** using **FastAPI, Asyncio, Next.js 16, SQLite (WAL mode), C++, and scikit-learn**. It ingests live market feeds from CoinDCX, fans out ticks across isolated per-user strategy engines, combines **technical indicators (EMA, Wilder RSI, Bollinger Band Width)** with a **C++ mean-reversion/Kelly Criterion microservice** and a **Random Forest ML veto filter**, and executes both simulated (paper) and real (live) trades with multi-layer risk circuit breakers, real-time WebSocket updates, and full walk-forward backtesting."

---

## 2. Tech Stack Overview

| Layer | Technologies Used | Key Files |
| :--- | :--- | :--- |
| **Backend API & Async Engine** | Python, FastAPI, Uvicorn, `asyncio`, `httpx`, `pydantic`, `loguru`, `slowapi` | [api.py](api.py), [main.py](main.py), [global_engine.py](global_engine.py) |
| **Trading Strategy & Risk** | Volatility-Adjusted DCA, 50-EMA, Wilder RSI, Bollinger Bands, Trailing Stop | [strategy.py](strategy.py), [order_manager.py](order_manager.py) |
| **Quant Microservice** | C++ (`math_engine.cpp` compiled to `quant_math.exe`) via `subprocess` stdin/stdout IPC + Python fallback | [quant_engine_cpp/math_engine.cpp](quant_engine_cpp/math_engine.cpp), [quant_bridge.py](quant_bridge.py) |
| **ML & Alternative Data** | `scikit-learn` (`RandomForestClassifier`), `pandas`, `pandas_ta`, `joblib`, Fear & Greed API, Gemini LLM reports | [ml_pipeline.py](ml_pipeline.py), [alt_data.py](alt_data.py), [llm_report.py](llm_report.py) |
| **Exchange Integration** | CoinDCX REST API (public market data + HMAC-SHA256 signed private endpoints) | [streamer.py](streamer.py), [exchange.py](exchange.py) |
| **Database & Persistence** | SQLite via `aiosqlite` (`WAL` journal mode, atomic `BEGIN IMMEDIATE` transactions) | [database.py](database.py), `paper_trading.db`, `history.db` |
| **Security & Auth** | `PyJWT` (HS256), `passlib`/`bcrypt`, Fernet (`cryptography`) key encryption, Email OTP, HttpOnly cookies, WS tickets | [auth.py](auth.py), [database.py](database.py) |
| **Frontend Dashboard** | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, TanStack React Query, Zustand, Recharts | [frontend/package.json](frontend/package.json), [frontend/src/app/page.tsx](frontend/src/app/page.tsx) |
| **Backtesting & Validation** | Event-driven simulator inheriting `StrategyEngine` with injectable clock, Walk-Forward regime ablation studies | [event_backtester.py](event_backtester.py), [backtest.py](backtest.py), [run_walkforward.py](run_walkforward.py) |
| **Deployment & DevOps** | Docker, Docker Compose (3 services: `backend`, `frontend`, `nginx`), Nginx reverse proxy (HTTP + WS upgrade) | [docker-compose.yml](docker-compose.yml), [Dockerfile](Dockerfile), [nginx.conf](nginx.conf) |

---

## 3. System Architecture & Data Flow

```mermaid
flowchart LR
    CDX["CoinDCX Public API\n(Ticker / Orderbook / Candles)"] -->|5s Poll| STR["Streamer\n(streamer.py)"]
    STR -->|TickerData| DQ["Shared data_queue\n(asyncio.Queue)"]
    STR -->|Broadcast WS| WS["WebSocket ConnectionManager"]

    DQ --> GE["GlobalEngine\n(Semaphore = 15)"]
    GE -->|Per-User Queue\nqsize < 10| SE["StrategyEngine\n(Per User)"]

    SE <-->|stdin/stdout IPC| CPP["C++ Quant Engine\n(Z-Score + Half-Kelly)"]
    SE -->|Features| ML["Random Forest ML Filter\n& Fear/Greed API"]
    SE -->|TradeSignal| OQ["User order_queue"]

    OQ --> OM["OrderManager\n(Per User)"]
    OM -->|Live Mode\nHMAC-SHA256| EX["CoinDCXClient\n(exchange.py)"]
    OM -->|Atomic SQLite Tx| DB[("paper_trading.db\nWAL Mode")]
    OM -->|Trade Event| WS
    OM -->|Alerts| TG["Telegram Bot API"]

    WS <-->|Ticket Auth| FE["Next.js 16 Frontend\n(React Query + Zustand)"]
    FE <-->|/api/proxy/*\nHttpOnly Cookie -> Bearer| API["FastAPI REST API"]
```

### Runtime Lifecycle (`main.py` & `api.py`)
1. **Single-Instance Lock**: `main.py` acquires an OS-level non-blocking file lock (`msvcrt.locking` on `bot.lock`) so duplicate bot instances cannot run concurrently and corrupt state.
2. **FastAPI Lifespan (`lifespan` in `api.py`)**:
   - Initializes SQLite multi-tenant schema (`database.init_db()`) and fails fast if `MASTER_ENCRYPTION_KEY` or `JWT_SECRET` is missing.
   - Fetches FX rates (`INR`, `EUR`) and spawns 4 background `asyncio` tasks:
     1. `Streamer.start()`: Polls CoinDCX tickers every ~5s and order books every 3s for all configured symbols.
     2. `GlobalEngine.start()`: Fans out market ticks to active users concurrently using `asyncio.Semaphore(15)` and per-user bounded queues (`qsize < 10` backpressure).
     3. `daily_summary_loop()`: Sends scheduled UTC midnight Telegram portfolio summaries.
     4. `position_reconciliation_loop()`: Every 5 minutes, compares live CoinDCX balances against `positions_live` in SQLite; if drift $> \max(2 \times \text{min\_qty},\ 0.5\%)$, it **automatically pauses trading** for that user.

---

## 4. Deep Dive into Core Components (What Interviewers Ask About)

### A. Multi-Layer Quantitative Trading Strategy (`strategy.py`)
The bot runs a **Volatility-Adjusted Hybrid DCA Engine** per user and per symbol (`SymbolState`), persisted in SQLite (`strategy_state`) so open DCA layers and trailing highs survive server restarts.

1. **Tick Aggregation**: `_CandleAggregator` rolls 5-second price ticks into 1-minute candles using wall-clock deadlines.
2. **Entry Gate (`_passes_entry_gate`)**:
   - **Primary Technical Path**: Price $> 50\text{-EMA}$ (uptrend confirmation) **AND** 14-period Wilder RSI $< \text{rsi\_entry\_gate}$ (default `40`, pullback entry).
   - **C++ Quant Override (`quant_bridge.py` / `math_engine.cpp`)**: Calculates 20-candle rolling Z-score and Bollinger Band Width (`bb_width = 4 * stddev / mean`).
     - Triggers `BUY` override if $Z \le -2.5$ with stabilizing 3-period momentum ($> -1\%$), or $Z \le -1.5$ in low volatility ($\text{bb\_width} < 0.02$).
     - Sizes the trade using **Half-Kelly Criterion**: $f^* = W - \frac{1 - W}{R}$ (with $R=1.0$), halved for safety, clamped to `[1%, 8%]` of starting balance, and halved again if $\text{bb\_width} > 0.03$.
   - **Alternative Data Veto (`alt_data.py`)**: Queries `api.alternative.me/fng/` (cached 1 hour) and **vetoes** new entries during `"Extreme Greed"`.
   - **ML Predictive Veto (`ml_pipeline.py`)**: Trained `RandomForestClassifier` (`models/rf_model.pkl`) on `rsi`, `macd`, and `z_score` predicts whether price hits $+1\%$ profit before $-1\%$ stop within 15 candles. If win probability $< 50\%$, it vetoes the entry.
3. **Volatility-Adjusted DCA Grid**:
   - Grid spacing dynamically switches between `grid_tight` (3%) and `grid_wide` (5%) based on Bollinger Band Width (`BB_VOLATILITY_THRESH = 0.02`), scaled as $\max(\text{base\_grid}, 0.5 \times \text{bb\_width})$.
   - Averages down when price drops below `last_buy_price * (1 - grid)`, capped at `max_dca_layers` (4) and `max_position_size`, scaling order size by `volume_multiplier` ($1.35^n$), while skipping the neutral RSI zone (48–58).
4. **3-Tranche Exit Engine + Time-Stop Decay**:
   - **TP1 (40%)**: Sold at $1\times \text{entry\_grid}$ above volume-weighted average entry (targets decay toward break-even between 24h–72h if stuck).
   - **TP2 (35%)**: Sold at $2\times \text{entry\_grid}$ above average entry.
   - **TP3 (25%)**: Exited via a **Trailing Stop** at $0.8\times \text{entry\_grid}$ below `trail_high`.
   - **Time Stop**: Liquidates at market if a position stays stuck $> 72\text{ hours}$.
5. **Auto-Tune Mode**: Periodically evaluates 70-day SMA on 1D candles (`_update_macro_regimes`) to classify Bull vs. Bear regimes and 5m candle volume surges (`_update_volume_profiles`), dynamically tightening/widening grids, RSI thresholds, and TP tranches.

---

### B. 4-Tier Risk Management & Fail-Safes
1. **Black Swan Circuit Breaker**: If price drops $> 15\%$ within 60 seconds (12 ticks), immediately market-sells any open position and soft-bans the symbol for 2 hours (permanent ban after 3 events in 24h).
2. **Global Kill Switch**: If total unrealized PnL drops $\le -15\%$ of starting balance, halts the engine (`bot_halted = True`) and runs `_staggered_panic_sell()` (closing positions 30s apart to minimize market slippage).
3. **Peak-Equity Max Drawdown**: Tracks `peak_equity = max(peak_equity, starting_balance + session_pnl + total_unrealized)`; triggers full halt + staggered panic sell if drawdown reaches `max_drawdown_pct`.
4. **Per-Symbol Stop Loss**: Hard exit if price drops below `avg_entry * (1 - per_trade_stop_pct)` (default 8%), followed by a 120s re-entry cooldown.

---

### C. Database Integrity & Multi-Tenancy (`database.py`)
- **Strict Paper/Live Isolation**: Separate tables (`wallet_paper` / `wallet_live`, `positions_paper` / `positions_live`, `trades_paper` / `trades_live`) validated via `_safe_mode(mode)` allowlist to prevent SQL injection on dynamic table names.
- **SQLite Concurrency & Atomicity**:
  - Uses `PRAGMA journal_mode=WAL;` and `PRAGMA busy_timeout=5000;` so concurrent reads don't block writes.
  - `execute_trade()` wraps balance checks, position quantity validation, weighted average entry updates, wallet deductions/credits, and trade ledger inserts inside a single `BEGIN IMMEDIATE` transaction—preventing race conditions or partial writes.
- **Credential Encryption**: User CoinDCX API keys and secrets are encrypted at rest in SQLite using **Fernet symmetric encryption** (`MASTER_ENCRYPTION_KEY` from env).

---

### D. Live Order Execution & Fault Tolerance (`order_manager.py` & `exchange.py`)
- **Exchange First, DB Second**: In `live` mode, the bot syncs live balances first, sends the signed HMAC-SHA256 order to CoinDCX, and **only writes to the DB after exchange confirmation** (using actual returned `price_per_unit`, `fee_amount`, and `total_quantity`).
- **Pre-Flight Exchange Precision Checks (`CoinDCXClient.place_order`)**: Caches `/exchange/v1/markets_details` (1h TTL) and enforces `target_precision`, `base_precision`, `min_quantity`, and `min_notional` locally before sending requests.
- **Phantom-Fill Guard on Timeout**: Live orders have a 30s `asyncio.wait_for` timeout. If CoinDCX times out, the bot fetches balances again to check if the asset balance changed (detecting a phantom fill), **pauses the bot first** (`is_paused = True`) to prevent duplicate orders/desync, and sends a critical Telegram alert.

---

### E. Security & Authentication Architecture
1. **Password & OTP Verification**: Passwords hashed with `bcrypt` (`passlib`). Registration requires 6-digit email OTP verification (hashed OTP, expiry, attempt limit) and endpoints are rate-limited with `slowapi` (`5/min` register/verify, `10/min` login).
2. **Backend-for-Frontend (BFF) Cookie Proxy**:
   - FastAPI issues a 7-day HS256 JWT stored in an `HttpOnly`, `SameSite=Lax` cookie (`token`).
   - Next.js middleware (`frontend/src/middleware.ts`) protects all dashboard routes using the cookie.
   - Browser requests go to `/api/proxy/[...path]`, which reads the `HttpOnly` cookie on the Next.js server and injects `Authorization: Bearer <token>` before forwarding to FastAPI—keeping the JWT completely inaccessible to client-side JS (XSS protection).
3. **Single-Use WebSocket Tickets**: Because browsers can't easily attach custom `Authorization` headers to native `WebSocket` connections, the frontend fetches a one-time UUID ticket via `GET /api/ws-ticket` (authenticated via proxy) and connects to `/ws?ticket=<uuid>`, which FastAPI pops (`ws_tickets.pop`) immediately on handshake.

---

### F. Backtesting & Validation (`event_backtester.py` & `run_walkforward.py`)
- **Zero-Skew Event-Driven Backtester**: `EventDrivenBacktester` **subclasses `StrategyEngine` directly** and injects `_sim_clock` via `_now()`, meaning the exact same production entry/exit/risk code runs against historical 1m candles in `history.db` without look-ahead bias.
- **Walk-Forward / Regime Ablation**: `run_walkforward.py` evaluates strategy parameter variants across distinct market regimes (`Pre-peak Bull`, `Crash`, `Chop / Distribution`, `Full Year`) tracking return %, max drawdown %, win rate, profit factor, and PnL breakdown by exit label (`TP1`, `TP2`, `TP3`, `STOP-LOSS`, `TIME-STOP`).

---

## 5. Quick Reference: Key Files

| File | Responsibility |
| :--- | :--- |
| [main.py](main.py) | Single-instance lock (`bot.lock`) + runs Uvicorn on `127.0.0.1:8000` |
| [api.py](api.py) | FastAPI app, lifespan tasks, REST endpoints, WS endpoint, 5-min live reconciliation loop |
| [global_engine.py](global_engine.py) | Multi-tenant dispatcher routing ticks to per-user engines via `Semaphore(15)` |
| [streamer.py](streamer.py) | Async CoinDCX ticker & orderbook poller with exponential backoff on HTTP 429/errors |
| [strategy.py](strategy.py) | Core `StrategyEngine` & `SymbolState` (indicators, DCA, 3-tranche TP, risk layers) |
| [quant_bridge.py](quant_bridge.py) | Thread-safe stdin/stdout IPC wrapper around C++ `quant_math.exe` with Python fallback |
| [order_manager.py](order_manager.py) | Executes paper/live trades, slippage/fee calculation, timeout phantom-fill recovery, Telegram alerts |
| [exchange.py](exchange.py) | `CoinDCXClient` with HMAC-SHA256 auth and market precision/notional validation |
| [database.py](database.py) | `aiosqlite` WAL DB layer, atomic `execute_trade`, Fernet encryption, multi-tenant config |
| [auth.py](auth.py) | JWT creation/verification and `bcrypt` password hashing |
| [ml_pipeline.py](ml_pipeline.py) | Offline `RandomForestClassifier` training pipeline on `history.db` |
| [event_backtester.py](event_backtester.py) | Subclasses `StrategyEngine` to replay historical candles with simulated wallet |

---

## 6. High-Probability Interview Questions & Answers

### 1. System Design & Architecture
**Q: How did you design this bot to support multiple users concurrently without one slow user blocking everyone else?**
> "I used a **fan-out actor-like architecture** in `GlobalEngine`. A single `Streamer` polls CoinDCX once and pushes `TickerData` into a shared queue—avoiding redundant exchange API calls per user (which would hit rate limits). `GlobalEngine` reads from this queue and dispatches ticks concurrently across active users using `asyncio.gather` bounded by `asyncio.Semaphore(15)`. Each user has their own isolated `u_data_queue`, `u_order_queue`, `StrategyEngine`, and `OrderManager`. To prevent memory bloat if a user's loop falls behind, I apply bounded backpressure (`if q.qsize() < 10`), dropping stale ticks for that user without blocking other tenants."

**Q: Why did you build a C++ microservice (`math_engine.cpp`) and communicate over `stdin`/`stdout` instead of writing everything in Python?**
> "Statistical calculations like rolling variance, Z-scores, Bollinger Band Width, and Kelly fractions run on hot paths across multiple symbols and users. Isolating that in a compiled C++ binary (`ios_base::sync_with_stdio(false)`) eliminates Python interpreter loop overhead. Using persistent `subprocess.Popen` with line-buffered `stdin`/`stdout` pipes avoids process-spawning overhead on every tick while keeping a clean process boundary—and because `quant_bridge.py` wraps calls in a `threading.Lock` and includes an identical pure-Python fallback, the system keeps running seamlessly even if the Windows binary hits a DLL relocation error (`WinError 623`) or isn't compiled on Linux."

### 2. Concurrency, Databases & Consistency
**Q: SQLite is a single-writer database. How did you avoid `database is locked` errors and race conditions under async multi-tenant execution?**
> "Three layers: First, I enabled **WAL mode** (`PRAGMA journal_mode=WAL`) and a **5-second `busy_timeout`** so readers (API dashboard queries) don't block writers and concurrent writes wait gracefully. Second, `execute_trade()` uses `BEGIN IMMEDIATE` to acquire a write lock upfront before reading balances/positions and updating wallet, position, and trade tables atomically—eliminating check-then-act race conditions (like double-spending paper balance on simultaneous signals). Third, `SymbolState` uses an `order_pending` in-flight guard so a second order isn't queued for the same symbol while one is still executing."

**Q: What happens in live trading if CoinDCX times out mid-order? How do you prevent your DB from going out of sync with the exchange?**
> "In `OrderManager`, live orders are executed against CoinDCX *before* touching the DB, guarded by a 30-second timeout. If a timeout occurs, the order might still have executed on the exchange ('phantom fill'). So the bot re-fetches live balances to check if the base asset delta matches ~95% of the requested quantity, **immediately pauses the bot** (`is_paused = True`) so no further orders fire, and sends a high-priority Telegram alert specifying whether it appears filled or unknown. Additionally, `api.py` runs a 5-minute `position_reconciliation_loop` that compares CoinDCX balances with `positions_live` and auto-pauses if drift exceeds 0.5%."

### 3. Security & Full-Stack Engineering
**Q: How do you protect JWTs and WebSockets in the Next.js + FastAPI architecture?**
> "FastAPI sets the JWT inside an `HttpOnly`, `SameSite=Lax` cookie so JavaScript in the browser cannot read it (mitigating XSS token theft). All frontend API calls go through a Next.js Route Handler (`/api/proxy/[...path]`), which reads the `HttpOnly` cookie server-side and attaches `Authorization: Bearer <token>` when calling FastAPI. Because standard browser WebSocket clients cannot attach custom headers or rely on cross-port cookies in dev, the frontend fetches a **one-time UUID ticket** via `/api/ws-ticket` and passes it in the WS URL; FastAPI validates and immediately removes it via `ws_tickets.pop(ticket, None)`."

**Q: Tell me about a tricky bug you encountered and fixed in this project.**
> Pick any of these real examples from the repo:
> 1. **HttpOnly Logout Bug**: Initially, the sidebar logout button tried clearing the cookie via `document.cookie = "token=; ..."`, which silently failed because `HttpOnly` cookies cannot be modified by client JS—causing Next.js `middleware.ts` to immediately bounce the user back to `/`. I fixed it by adding `api.logout()` calling `POST /api/proxy/auth/logout`, clearing the `HttpOnly` cookie server-side (with a proxy fallback), disconnecting `wsManager`, and clearing React Query's cache.
> 2. **WebSocket Dev Proxy Error**: In local dev, `WS_URL` pointed to `window.location.host/ws` (`localhost:3000/ws`), but Next.js HTTP `rewrites()` don't upgrade WebSocket handshakes, causing silent `onerror: {}`. Updating `getWsUrl()` to route port `3000` directly to FastAPI on port `8000` (while keeping `/ws` behind Nginx in production) resolved it.
> 3. **Paused Users Losing Price/Chart Feeds**: `get_all_active_symbols()` originally filtered `WHERE is_paused = 0`, meaning pausing trading stopped price polling for custom coins like `DOGE/USDT` and `ZEC/USDT`, and bare symbols like `ZEC` failed CoinDCX's `B-ZEC_USDT` candle format. Decoupling price ingestion from `is_paused` and normalizing symbols fixed both.

### 4. Quantitative Finance & ML
**Q: Why use a 3-tranche exit with a trailing stop instead of a single fixed take-profit?**
> "Crypto exhibits fat-tailed moves. A single tight TP caps upside during breakouts, while a wide TP risks round-tripping profits back to stop-loss during chop. Taking 40% at $1\times$ grid and 35% at $2\times$ grid locks in realized gains and reduces cost exposure, while leaving 25% on a $0.8\times$ grid trailing stop captures asymmetric upside—and the 24h target decay / 72h time-stop solves opportunity cost when capital gets trapped sideways."

**Q: How do you prevent look-ahead bias between your backtester and live strategy?**
> "`EventDrivenBacktester` inherits directly from `StrategyEngine` and overrides `_now()` with an event-driven `_sim_clock` synced to each historical candle's timestamp. Because both backtest and live paths execute the exact same `StrategyEngine` decision logic, indicators, and state machine, strategy behavior stays consistent across historical validation and live trading."

---

## 7. Resume Bullet Points (Ready to Use)

- **Architected a multi-tenant algorithmic crypto trading platform** (FastAPI, Asyncio, Next.js 16, SQLite WAL) supporting concurrent paper and live trading across isolated per-user strategy engines and bounded async queues.
- **Engineered a hybrid quantitative & ML signal pipeline** combining 50-EMA/Wilder-RSI/Bollinger-Band-Width DCA logic, a **C++ stdin/stdout microservice** for rolling Z-score and Half-Kelly position sizing, a `scikit-learn` Random Forest trade-veto classifier, and Fear & Greed macro filtering.
- **Built fault-tolerant order execution and risk controls**, including HMAC-SHA256 CoinDCX integration, atomic SQLite (`BEGIN IMMEDIATE`) trade ledgers, 30s timeout phantom-fill detection, 5-minute exchange balance reconciliation, black-swan circuit breakers, and staggered panic liquidation.
- **Implemented production security & real-time UI**: `HttpOnly` JWT BFF proxy, Fernet-encrypted API credentials, single-use WebSocket ticket auth, and an interactive React Query / Recharts dashboard with live order books and backtest analytics.
