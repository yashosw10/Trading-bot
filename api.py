import asyncio

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from fastapi import Request
limiter = Limiter(key_func=get_remote_address)

import config  # Load project environment before importing auth/database consumers.
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, BackgroundTasks, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from loguru import logger

import auth
from fastapi import Depends

import database
from streamer import Streamer
from strategy import StrategyEngine
from order_manager import OrderManager
def _get_parsed_symbols(config: dict, default=None) -> list:
    if default is None:
        default = ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT", "XRP/USDT"]
    symbols = config.get("symbols", default)
    if isinstance(symbols, str):
        return [s.strip() for s in symbols.split(",") if s.strip()]
    elif isinstance(symbols, list):
        return symbols
    return default

async def daily_summary_loop(shutdown_event: asyncio.Event):
    import utils
    while not shutdown_event.is_set():
        now = datetime.now(timezone.utc)
        next_midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        sleep_seconds = (next_midnight - now).total_seconds()
        
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=sleep_seconds)
            break
        except asyncio.TimeoutError:
            pass
            
        await utils.send_daily_summary()


async def position_reconciliation_loop(shutdown_event: asyncio.Event):
    # wait 60s before first run to let bot settle
    try:
        await asyncio.wait_for(shutdown_event.wait(), timeout=60.0)
        return
    except asyncio.TimeoutError:
        pass

    while not shutdown_event.is_set():
        try:
            users = await database.get_all_users()
            sem = asyncio.Semaphore(15)
            
            async def _check_user_reconciliation(user_id):
                config = await database.get_bot_config(user_id)
                if config.get("mode", "paper") == "live":
                    from exchange import CoinDCXClient
                    client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
                    live_balances = await client.get_balances()
                    if isinstance(live_balances, list):
                        exchange_assets = {b.get("currency"): float(b.get("balance", 0.0)) for b in live_balances}
                        
                        symbols_to_check = _get_parsed_symbols(config, [])
                        for symbol in symbols_to_check:
                            # e.g. BTC/USDT -> base = BTC
                            base_asset = symbol.split('/')[0] if '/' in symbol else symbol
                            db_pos = await database.get_position(symbol, user_id, mode="live")
                            db_amount = float(db_pos.get("amount", 0.0)) if db_pos else 0.0
                            
                            exchange_amount = exchange_assets.get(base_asset, 0.0)
                            
                            min_quantity = await client.get_min_quantity_for_symbol(symbol)
                            
                            # drift > 0.5% of db_amount, floored at 2x exchange minimum dust
                            drift = abs(exchange_amount - db_amount)
                            threshold = max(min_quantity * 2, db_amount * 0.005)
                            
                            if drift > threshold:
                                logger.error(f"POSITION DRIFT DETECTED for User {user_id}, {symbol}! DB: {db_amount}, Exchange: {exchange_amount}")
                                config["is_paused"] = True
                                await database.update_bot_config(config, user_id)
                                logger.error("Trading has been PAUSED to prevent further drift. Manual intervention required.")
            
            tasks = []
            for u in users:
                async def bounded_check(uid=u["id"]):
                    async with sem:
                        await _check_user_reconciliation(uid)
                tasks.append(asyncio.create_task(bounded_check()))
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for idx, res in enumerate(results):
                if isinstance(res, Exception):
                    logger.error(f"Reconciliation error for user {users[idx]['id']}: {res}")
                            
        except Exception as e:
            logger.exception(f"Reconciliation loop error: {e}")
            
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=300.0) # Run every 5 mins
            break
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    os.makedirs("logs", exist_ok=True)
    logger.add("logs/bot.log", rotation="10 MB", retention="5 days", level="INFO")
    logger.info("Initializing Crypto Paper Trading Bot with FastAPI Lifespan...")
    
    await database.init_db()
    
    import utils
    await utils.update_fx_rates()
    
    shutdown_event = asyncio.Event()
    data_queue = asyncio.Queue()
    order_queue = asyncio.Queue()

    async def broadcast_ws(msg: str, user_id: int = None):
        if user_id is not None:
            await manager.broadcast_to_user(user_id, msg)
        else:
            await manager.broadcast(msg)

    from global_engine import GlobalEngine
    streamer = Streamer(queue=data_queue, symbol='BTC/USDT', broadcast_cb=broadcast_ws)
    global_engine = GlobalEngine(data_queue=data_queue, broadcast_ws=broadcast_ws)
    
    # Attach to app state so we can access them later if needed
    app.state.global_engine = global_engine
    app.state.streamer = streamer
    app.state.streamer_task = asyncio.create_task(streamer.start(shutdown_event))
    app.state.global_engine_task = asyncio.create_task(global_engine.start(shutdown_event))
    app.state.daily_summary_task = asyncio.create_task(daily_summary_loop(shutdown_event))
    app.state.reconciliation_task = asyncio.create_task(position_reconciliation_loop(shutdown_event))
    
    yield
    
    logger.warning("FastAPI shutdown! Gracefully stopping bot components...")
    shutdown_event.set()
    
    tasks = [
        app.state.streamer_task, 
        app.state.global_engine_task, 
        app.state.daily_summary_task,
        app.state.reconciliation_task
    ]
    for task in tasks:
        if not task.done():
            task.cancel()
            
    await asyncio.gather(*tasks, return_exceptions=True)
    logger.info("Bot shutdown complete.")

app = FastAPI(title="Trading Bot API", lifespan=lifespan)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


from pydantic import BaseModel
class AuthRequest(BaseModel):
    email: str
    password: str

class VerifyRequest(BaseModel):
    email: str
    otp: str

class ResendOTPRequest(BaseModel):
    email: str

async def send_otp_email(to_email: str, otp: str):
    import smtplib
    from email.message import EmailMessage
    import asyncio
    
    smtp_server = os.environ.get("SMTP_SERVER")
    if not smtp_server:
        logger.warning("Verification email is not configured; OTP delivery is unavailable")
        return
        
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER")
    smtp_pass = os.environ.get("SMTP_PASS")
    
    msg = EmailMessage()
    msg.set_content(f"Your verification code is: {otp}\nThis code will expire in 10 minutes.")
    msg["Subject"] = "Verify your Trading Bot account"
    msg["From"] = smtp_user
    msg["To"] = to_email
    
    def send_email_sync():
        server = smtplib.SMTP(smtp_server, smtp_port, timeout=10)
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
        server.quit()
        
    try:
        await asyncio.to_thread(send_email_sync)
        logger.info(f"Successfully sent OTP email to {to_email}")
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")

@app.post("/api/auth/register")
@limiter.limit("5/minute")
async def register(req: AuthRequest, request: Request, bg_tasks: BackgroundTasks):
    from fastapi import HTTPException
    existing = await database.get_user_by_email(req.email)
    if existing:
        if existing.get("is_verified"):
            raise HTTPException(status_code=400, detail="Email already registered")
        else:
            otp = await database.resend_otp(req.email)
            bg_tasks.add_task(send_otp_email, req.email, otp)
            return {"status": "verification_required", "email": req.email, "user_id": existing["id"]}
            
    pwd_hash = auth.get_password_hash(req.password)
    user_id, otp = await database.create_user(req.email, pwd_hash)
    
    bg_tasks.add_task(send_otp_email, req.email, otp)
    
    return {"status": "verification_required", "email": req.email, "user_id": user_id}

@app.post("/api/auth/login")
@limiter.limit("10/minute")
async def login(req: AuthRequest, request: Request, response: Response):
    from fastapi import HTTPException
    user = await database.get_user_by_email(req.email)
    if not user or not auth.verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    if not user.get("is_verified"):
        raise HTTPException(status_code=403, detail="Email not verified")
        
    token = auth.create_access_token({"sub": str(user["id"])})
    is_prod = os.getenv("NODE_ENV") == "production"
    response.set_cookie(key="token", value=token, httponly=True, secure=is_prod, samesite="lax", max_age=604800)
    return {"status": "success", "user_id": user["id"]}

@app.post("/api/auth/verify")
@limiter.limit("5/minute")
async def verify_email(req: VerifyRequest, request: Request):
    from fastapi import HTTPException
    success, message = await database.verify_user(req.email, req.otp)
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"status": "success", "message": message}

@app.post("/api/auth/resend-otp")
@limiter.limit("1/minute")
async def resend_otp(req: ResendOTPRequest, request: Request, bg_tasks: BackgroundTasks):
    from fastapi import HTTPException
    user = await database.get_user_by_email(req.email)
    if not user:
        raise HTTPException(status_code=400, detail="User not found")
    if user.get("is_verified"):
        raise HTTPException(status_code=400, detail="User is already verified")
        
    otp = await database.resend_otp(req.email)
    
    bg_tasks.add_task(send_otp_email, req.email, otp)
    
    return {"status": "success", "message": "A new OTP has been sent"}

@app.get("/api/auth/me")
async def get_me(user_id: int = Depends(auth.get_current_user)):
    return {"user_id": user_id}

@app.post("/api/auth/logout")
async def logout(response: Response):
    is_prod = os.getenv("NODE_ENV") == "production"
    response.delete_cookie(
        key="token",
        path="/",
        httponly=True,
        secure=is_prod,
        samesite="lax"
    )
    return {"status": "success", "message": "Logged out successfully"}


import os

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def request_logger(request: Request, call_next):
    logger.info(f"API Request: {request.method} {request.url.path} from {request.client.host}")
    response = await call_next(request)
    logger.info(f"API Response: {request.method} {request.url.path} - Status: {response.status_code}")
    return response

import uuid
ws_tickets = {}

@app.get("/api/ws-ticket")
async def get_ws_ticket(user_id: int = Depends(auth.get_current_user)):
    if not await database.is_verified_user(user_id):
        raise HTTPException(status_code=403, detail="Verified account required")
    ticket = str(uuid.uuid4())
    ws_tickets[ticket] = (user_id, asyncio.get_running_loop().time() + 60)
    
    async def expire_ticket():
        await asyncio.sleep(60)
        ws_tickets.pop(ticket, None)
    
    asyncio.create_task(expire_ticket())
    return {"ticket": ticket}


class ConnectionManager:
    def __init__(self):
        self.active_connections = {}

    async def connect(self, websocket, user_id):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)

    def disconnect(self, websocket, user_id):
        if user_id in self.active_connections and websocket in self.active_connections[user_id]:
            self.active_connections[user_id].remove(websocket)

    async def broadcast_to_user(self, user_id, message: str):
        if user_id in self.active_connections:
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_text(message)
                except Exception:
                    pass

    async def broadcast(self, message: str):
        for user_id in self.active_connections:
            await self.broadcast_to_user(user_id, message)

manager = ConnectionManager()

from pydantic import BaseModel

class AddFundsRequest(BaseModel):
    currency: str
    amount: float
    clear_history: bool = False

@app.post("/api/add-funds")
async def add_funds(req: AddFundsRequest, request: Request, user_id: int = Depends(auth.get_current_user)):
    from fastapi import HTTPException
    import math
    if math.isnan(req.amount) or math.isinf(req.amount) or req.amount > 1_000_000_000:
        raise HTTPException(status_code=400, detail="Invalid amount")
        
    if req.currency not in ['USD', 'INR', 'EUR']:
        raise HTTPException(status_code=400, detail="Invalid currency")
        
    # Sync other currencies
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    
    usd_to_inr = await database.get_fx_rate("INR")
    usd_to_eur = await database.get_fx_rate("EUR")

    if req.currency == 'USD':
        await database.add_balance('USD', req.amount, user_id, mode=mode)
        await database.add_balance('INR', req.amount * usd_to_inr, user_id, mode=mode)
        await database.add_balance('EUR', req.amount * usd_to_eur, user_id, mode=mode)
    elif req.currency == 'INR':
        usd_amount = req.amount / usd_to_inr
        await database.add_balance('USD', usd_amount, user_id, mode=mode)
        await database.add_balance('EUR', usd_amount * usd_to_eur, user_id, mode=mode)
        await database.add_balance('INR', req.amount, user_id, mode=mode)
    elif req.currency == 'EUR':
        usd_amount = req.amount / usd_to_eur
        await database.add_balance('USD', usd_amount, user_id, mode=mode)
        await database.add_balance('INR', usd_amount * usd_to_inr, user_id, mode=mode)
        await database.add_balance('EUR', req.amount, user_id, mode=mode)

    if req.clear_history:
        await database.clear_history(user_id, mode=mode)
        
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if strategy:
        strategy.starting_balance = await database.get_balance(strategy.fiat_currency, user_id, mode=mode)
        
    return {"status": "success", "message": f"Added {req.amount} to {req.currency} balance"}

@app.get("/api/balances")
async def get_balances(user_id: int = Depends(auth.get_current_user)):
    config = await database.get_bot_config(user_id)
    if config.get("mode") == "live":
        from exchange import CoinDCXClient
        client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
        import httpx
        try:
            live_balances = await client.get_balances()
        except (httpx.RequestError, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Exchange API unavailable or rejected request")
        usd = 0.0
        if isinstance(live_balances, list):
            for b in live_balances:
                if b.get("currency") == "USDT":
                    usd = float(b.get("balance", 0.0))
                    break
        usd_to_inr = await database.get_fx_rate("INR")
        usd_to_eur = await database.get_fx_rate("EUR")
        return {"USD": round(usd, 2), "INR": round(usd * usd_to_inr, 2), "EUR": round(usd * usd_to_eur, 2)}
    else:
        usd = await database.get_balance("USD", user_id, mode="paper")
        inr = await database.get_balance("INR", user_id, mode="paper")
        eur = await database.get_balance("EUR", user_id, mode="paper")
        return {"USD": usd, "INR": inr, "EUR": eur}

@app.get("/api/positions")
async def get_positions(user_id: int = Depends(auth.get_current_user)):
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    symbols = _get_parsed_symbols(config, [])
    positions = {}
    for symbol in symbols:
        pos = await database.get_position(symbol, user_id, mode=mode)
        if pos and pos.get("amount", 0) > 0:
            positions[symbol] = pos
    return positions

@app.get("/api/total-profit")
async def api_get_total_profit(currency: str = "USD", user_id: int = Depends(auth.get_current_user)):
    # All trades are stored with fiat_currency='USD'.
    # Always fetch the USD sum, then convert to the requested currency.
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    profit_usd = await database.get_total_profit("USD", user_id, mode=mode)
    usd_to_inr = await database.get_fx_rate("INR")
    usd_to_eur = await database.get_fx_rate("EUR")
    if currency == "INR":
        return {"total_profit": round(profit_usd * usd_to_inr, 2)}
    elif currency == "EUR":
        return {"total_profit": round(profit_usd * usd_to_eur, 2)}
    return {"total_profit": round(profit_usd, 2)}

@app.get("/api/invested")
async def get_invested(user_id: int = Depends(auth.get_current_user)):
    """Returns total fiat currently deployed in open positions.
    Reads directly from the positions table (amount × average_price_usd).
    """
    import aiosqlite
    usd_to_inr = await database.get_fx_rate("INR")
    usd_to_eur = await database.get_fx_rate("EUR")
    invested_usd = 0.0
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    
    async with aiosqlite.connect(database.DB_FILE) as db:
        async with db.execute(
            f"SELECT amount, average_price_usd FROM positions_{mode} WHERE amount > 0.000001 AND user_id = ?",
            (user_id,)
        ) as cur:
            async for row in cur:
                amount, avg_price_usd = row[0], row[1]
                if avg_price_usd and avg_price_usd > 0:
                    invested_usd += amount * avg_price_usd
    return {
        "USD": round(invested_usd, 2),
        "INR": round(invested_usd * usd_to_inr, 2),
        "EUR": round(invested_usd * usd_to_eur, 2),
    }

@app.get("/api/fx-rates")
async def api_get_fx_rates():
    inr = await database.get_fx_rate("INR")
    eur = await database.get_fx_rate("EUR")
    return {"INR": inr, "EUR": eur}

@app.get("/api/trades")
async def get_trades(user_id: int = Depends(auth.get_current_user)):
    import aiosqlite
    trades = []
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    
    async with aiosqlite.connect(database.DB_FILE) as db:
        async with db.execute(f'SELECT symbol, side, fiat_currency, amount, price, fee, pnl_fiat, pnl_percent, timestamp FROM trades_{mode} WHERE user_id = ? ORDER BY id DESC LIMIT 50', (user_id,)) as cursor:
            async for row in cursor:
                trades.append({
                    "symbol": row[0],
                    "side": row[1],
                    "fiat_currency": row[2],
                    "amount": row[3],
                    "price": row[4],
                    "fee": row[5],
                    "pnl_fiat": row[6],
                    "pnl_percent": row[7],
                    "timestamp": row[8] + "Z" if row[8] and not row[8].endswith("Z") else row[8]
                })
    return trades

@app.get("/api/trades/export")
async def export_trades_csv(user_id: int = Depends(auth.get_current_user)):
    import csv
    import io
    
    config = await database.get_bot_config(user_id)
    mode = config.get("mode", "paper")
    
    output = io.StringIO()
    output.write('\ufeff')  # UTF-8 BOM for Excel compatibility
    writer = csv.writer(output)
    writer.writerow(["Timestamp (UTC)", "Symbol", "Side", "Fiat Currency", "Amount", "Price", "Fee", "PnL (Fiat)", "PnL (%)"])
    
    async with database.get_db_conn() as db:
        async with db.execute(
            f'SELECT symbol, side, fiat_currency, amount, price, fee, pnl_fiat, pnl_percent, timestamp FROM trades_{mode} WHERE user_id = ? ORDER BY id DESC', 
            (user_id,)
        ) as cursor:
            async for row in cursor:
                ts = row[8] + "Z" if row[8] and not row[8].endswith("Z") else (row[8] or "")
                writer.writerow([
                    ts,
                    row[0],
                    row[1].upper() if row[1] else "",
                    row[2] or "USD",
                    f"{row[3]:.8f}".rstrip('0').rstrip('.') if row[3] is not None else "0",
                    f"{row[4]:.4f}".rstrip('0').rstrip('.') if row[4] is not None else "0",
                    f"{row[5]:.4f}".rstrip('0').rstrip('.') if row[5] is not None else "0",
                    f"{row[6]:+.2f}" if row[6] is not None else "+0.00",
                    f"{row[7]:+.2f}%" if row[7] is not None else "+0.00%"
                ])
                
    csv_bytes = output.getvalue().encode('utf-8')
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename=trades_history_{today_str}.csv"
        }
    )

@app.get("/api/ohlcv")
async def get_ohlcv(symbol: str = "BTC/USDT", interval: str = "1h", limit: int = 100):
    import httpx
    
    # Normalize symbol e.g. "ZEC" -> "ZEC/USDT"
    clean_sym = symbol.strip().upper()
    if "/" not in clean_sym:
        clean_sym = f"{clean_sym}/USDT"
        
    # Format symbol for CoinDCX e.g. BTC/USDT -> B-BTC_USDT
    market = f"B-{clean_sym.replace('/', '_')}"
    
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://public.coindcx.com/market_data/candles",
                params={"pair": market, "interval": interval, "limit": limit}
            )
            if resp.status_code == 200:
                candles = resp.json()
                data = []
                for c in candles:
                    data.append({
                        "timestamp": c.get("time"),
                        "open": c.get("open"),
                        "high": c.get("high"),
                        "low": c.get("low"),
                        "close": c.get("close"),
                        "volume": c.get("volume")
                    })
                # CoinDCX returns newest first. Let's return oldest first for charts if needed,
                # actually charting libraries usually handle it, but typically oldest first is preferred.
                return data[::-1]
    except Exception as e:
        logger.error(f"Error fetching OHLCV: {e}")
        
    return []

@app.get("/api/macro-regimes")
async def api_get_macro_regimes(request: Request, user_id: int = Depends(auth.get_current_user)):
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if not strategy:
        return {}
    return strategy.macro_regimes

@app.post("/api/macro-regimes/refresh")
async def api_post_macro_regimes_refresh(request: Request, user_id: int = Depends(auth.get_current_user)):
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if not strategy:
        return {"status": "error", "message": "Strategy engine not loaded"}
    
    config = await database.get_bot_config(user_id)
    symbols = _get_parsed_symbols(config, [])
        
    if symbols:
        await strategy._update_macro_regimes(symbols)
    return {"status": "success"}

@app.get("/api/volume-profiles")
async def api_get_volume_profiles(request: Request, user_id: int = Depends(auth.get_current_user)):
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if not strategy:
        return {}
    return strategy.volume_profiles

@app.get("/api/config")
async def api_get_config(request: Request, user_id: int = Depends(auth.get_current_user)):
    config = await database.get_bot_config(user_id)
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    
    if not strategy:
        config["bot_halted"] = True
        config["is_panic_selling"] = False
        config["starting_balance"] = 0
    else:
        config["bot_halted"] = getattr(strategy, 'bot_halted', False)
        config["is_panic_selling"] = getattr(strategy, 'is_panic_selling', False)
        config["starting_balance"] = getattr(strategy, 'starting_balance', 10000)
    
    # Mask telegram token
    if config.get("telegram_bot_token"):
        token = config["telegram_bot_token"]
        if len(token) > 8:
            config["telegram_bot_token"] = f"{token[:4]}***{token[-4:]}"
        else:
            config["telegram_bot_token"] = "***"
            
    # Mask LLM API Key
    if config.get("llm_api_key"):
        token = config["llm_api_key"]
        if len(token) > 8:
            config["llm_api_key"] = f"{token[:4]}***{token[-4:]}"
        else:
            config["llm_api_key"] = "***"
            
    # Mask CoinDCX API Key and Secret
    if config.get("coindcx_api_key"):
        key = config["coindcx_api_key"]
        config["coindcx_api_key"] = f"{key[:4]}***{key[-4:]}" if len(key) > 8 else "***"
        
    if config.get("coindcx_api_secret"):
        config["coindcx_api_secret"] = "***"
            
    return config

@app.put("/api/config")
async def api_put_config(config: dict, request: Request, user_id: int = Depends(auth.get_current_user)):
    old_config = await database.get_bot_config(user_id)
    old_mode = old_config.get("mode", "paper")
    
    # Prevent saving masked token
    if config.get("telegram_bot_token") and "***" in config["telegram_bot_token"]:
        config["telegram_bot_token"] = old_config.get("telegram_bot_token", "")
        
    if config.get("llm_api_key") and "***" in config["llm_api_key"]:
        config["llm_api_key"] = old_config.get("llm_api_key", "")
        
    if config.get("coindcx_api_key") and "***" in config["coindcx_api_key"]:
        config["coindcx_api_key"] = old_config.get("coindcx_api_key", "")
        
    if config.get("coindcx_api_secret") == "***":
        # we don't return the secret at all, so just remove it from config 
        # so update_bot_config doesn't overwrite it with empty string
        config.pop("coindcx_api_secret", None)
    
    success = await database.update_bot_config(config, user_id)
    if success:
        new_mode = config.get("mode", old_mode)
        if new_mode != old_mode:
            ge = getattr(request.app.state, "global_engine", None)
            strategy = ge.user_engines.get(user_id) if ge else None
            if strategy:
                # Wipe memory of open positions for the old mode
                strategy.states.clear()
                # Refresh starting balance against the new mode
                strategy.starting_balance = await database.get_balance(strategy.fiat_currency, user_id, mode=new_mode)
                logger.info(f"Mode switched from {old_mode} to {new_mode}. Cleared strategy state memory.")
            
        return {"status": "success"}
    return {"status": "error", "message": "Failed to update config"}

@app.get("/api/indicators")
async def get_indicators(symbol: str = 'BTC/USDT', type: str = 'RSI', interval: str = '1h'):
    import pandas as pd
    import pandas_ta as ta
    ohlcv = await get_ohlcv(symbol, interval)
    if not ohlcv:
        return []
    
    df = pd.DataFrame(ohlcv)
    df.set_index(pd.DatetimeIndex(df['timestamp']), inplace=True)
    
    if type.upper() == 'RSI':
        df.ta.rsi(length=14, append=True)
        # Drop NaN
        df = df.dropna(subset=['RSI_14'])
        return [{"timestamp": row['timestamp'], "value": row['RSI_14']} for _, row in df.iterrows()]
        
    elif type.upper() == 'SMA':
        df.ta.sma(length=20, append=True)
        df = df.dropna(subset=['SMA_20'])
        return [{"timestamp": row['timestamp'], "value": row['SMA_20']} for _, row in df.iterrows()]
        
    elif type.upper() == 'EMA':
        df.ta.ema(length=20, append=True)
        df = df.dropna(subset=['EMA_20'])
        return [{"timestamp": row['timestamp'], "value": row['EMA_20']} for _, row in df.iterrows()]
        
    elif type.upper() == 'MACD':
        df.ta.macd(append=True)
        # MACD_12_26_9, MACDh_12_26_9, MACDs_12_26_9
        df = df.dropna(subset=['MACD_12_26_9'])
        return [{"timestamp": row['timestamp'], "macd": row['MACD_12_26_9'], "signal": row['MACDs_12_26_9'], "histogram": row['MACDh_12_26_9']} for _, row in df.iterrows()]
        
    elif type.upper() == 'BOLLINGER':
        df.ta.bbands(append=True)
        df = df.dropna(subset=['BBL_5_2.0_2.0'])
        return [{"timestamp": row['timestamp'], "lower": row['BBL_5_2.0_2.0'], "middle": row['BBM_5_2.0_2.0'], "upper": row['BBU_5_2.0_2.0']} for _, row in df.iterrows()]
    
    return []

@app.post("/api/bot/kill")
async def kill_bot(request: Request, user_id: int = Depends(auth.get_current_user)):
    """
    Sets bot state to KILLED, closes all positions + stops bot.
    """
    # Pause the bot so it doesn't immediately buy back in
    config = await database.get_bot_config(user_id)
    config['is_paused'] = True
    await database.update_bot_config(config, user_id)
    
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    
    if strategy:
        strategy.bot_halted = True
        asyncio.create_task(strategy._staggered_panic_sell())
    
    return {"status": "success", "message": "Kill switch activated. Closing all positions."}

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    ticket = websocket.query_params.get("ticket")
    ticket_data = ws_tickets.pop(ticket, None)
    if not ticket_data:
        await websocket.close(code=1008)
        return
    user_id, expires_at = ticket_data
    if asyncio.get_running_loop().time() > expires_at or not await database.is_verified_user(user_id):
        await websocket.close(code=1008)
        return
    await manager.connect(websocket, user_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, user_id)

@app.get("/api/health")
async def get_health(request: Request):
    import time
    start = time.time()
    db_status = "ok"
    try:
        import aiosqlite
        async with aiosqlite.connect(database.DB_FILE) as db:
            await db.execute("SELECT 1")
    except Exception:
        db_status = "error"
    db_latency = int((time.time() - start) * 1000)
    
    streamer = getattr(request.app.state, 'streamer', None)
    exc_latency = streamer.latency_ms if streamer else 0
    exc_status = "connected" if exc_latency > 0 else "error"
    
    strategy_task = getattr(request.app.state, 'strategy_task', None)
    strategy_status = "stopped" if (not strategy_task or strategy_task.done()) else "running"

    # Overall status
    is_healthy = db_status == "ok" and exc_status == "connected" and strategy_status == "running"
    
    return {
        "status": "healthy" if is_healthy else "degraded",
        "database": {
            "status": db_status,
            "latency_ms": db_latency
        },
        "websocket": {
            "status": "connected",
            "active_clients": len(manager.active_connections) if hasattr(manager, 'active_connections') else 0
        },
        "exchange": {
            "status": exc_status,
            "latency_ms": exc_latency
        },
        "strategy": {
            "status": strategy_status
        },
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

@app.post("/api/bot/pause")
async def pause_bot(user_id: int = Depends(auth.get_current_user)):
    config = await database.get_bot_config(user_id)
    config['is_paused'] = True
    await database.update_bot_config(config, user_id)
    return {"status": "success", "message": "Bot paused. Will not open new positions."}

@app.post("/api/bot/resume")
async def resume_bot(request: Request, user_id: int = Depends(auth.get_current_user)):
    config = await database.get_bot_config(user_id)
    config['is_paused'] = False
    await database.update_bot_config(config, user_id)

    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if strategy:
        strategy.bot_halted = False
    
    return {"status": "success", "message": "Bot resumed. Will resume strategy execution."}

@app.post("/api/bot/test-telegram")
async def test_telegram(user_id: int = Depends(auth.get_current_user)):
    from utils import send_telegram_alert
    try:
        config = await database.get_bot_config(user_id)
        token = config.get("telegram_bot_token")
        chat_id = config.get("telegram_chat_id")
        
        if not token or not chat_id:
            return {"status": "error", "message": "Credentials missing. Did you click 'Save Config' first?"}
            
        success, err_msg = await send_telegram_alert("🔔 <b>Test Alert</b>\nThis is a test message from your Trading Bot.", user_id=user_id)
        if success:
            return {"status": "success", "message": "Test alert sent! Check your Telegram app."}
        else:
            return {"status": "error", "message": f"Telegram Error: {err_msg}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

class OrderRequest(BaseModel):
    symbol: str
    side: str
    amount: float
    type: str = "market"

@app.post("/api/orders")
async def manual_order(order: OrderRequest, request: Request, user_id: int = Depends(auth.get_current_user)):
    from fastapi import HTTPException
    import math
    
    if math.isnan(order.amount) or math.isinf(order.amount) or order.amount <= 0 or order.amount > 1_000_000_000:
        raise HTTPException(status_code=400, detail="Invalid amount")
        
    if order.side.lower() not in ['buy', 'sell']:
        raise HTTPException(status_code=400, detail="Side must be 'buy' or 'sell'")
        
    config = await database.get_bot_config(user_id)
    allowed_symbols = _get_parsed_symbols(config)
    if order.symbol not in allowed_symbols:
        raise HTTPException(status_code=400, detail=f"Symbol {order.symbol} is not in the allowed watchlist")
        
    mode = config.get("mode", "paper")
    fee_rate = config.get("fee_rate", 0.001)
    
    ge = getattr(request.app.state, "global_engine", None)
    strategy = ge.user_engines.get(user_id) if ge else None
    if strategy and order.symbol in strategy.states:
        st = strategy.states[order.symbol]
        if st.order_pending:
            raise HTTPException(status_code=409, detail=f"An order for {order.symbol} is currently in flight. Please try again.")

    from utils import fetch_current_price
    
    price_usd = 0.0
    try:
        price_usd = await fetch_current_price(order.symbol)
    except Exception as e:
        logger.error(f"Failed to fetch live price for manual order: {e}")
        
    if price_usd <= 0:
        raise HTTPException(status_code=400, detail="Could not fetch valid price for execution.")
        
    exec_price = price_usd
    exec_fee = order.amount * price_usd * fee_rate
    exec_amount = order.amount
    pnl_fiat = 0.0
    pnl_percent = 0.0
    
    # Live execution on exchange
    if mode == "live":
        from exchange import CoinDCXClient
        client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
        import httpx
        import asyncio
        try:
            resp = await asyncio.wait_for(client.place_order(
                symbol=order.symbol,
                side=order.side.lower(),
                amount=order.amount,
                price=price_usd,
                order_type=order.type
            ), timeout=30.0)
        except (httpx.RequestError, httpx.HTTPStatusError, asyncio.TimeoutError) as e:
            raise HTTPException(status_code=502, detail=f"Manual order failed: {str(e)}")
            
        if not resp:
            raise HTTPException(status_code=500, detail="Exchange order failed to place")
        
        if resp.get('price_per_unit'):
            exec_price = float(resp['price_per_unit'])
        if resp.get('fee_amount'):
            exec_fee = float(resp['fee_amount'])
        if resp.get('total_quantity'):
            exec_amount = float(resp['total_quantity'])

    if order.side.lower() == 'sell':
        pos = await database.get_position(order.symbol, user_id, mode=mode)
        if pos:
            avg_price = pos.get('average_price_usd', 0)
            if avg_price > 0:
                cost_basis = avg_price * exec_amount
                sale_value = exec_price * exec_amount
                pnl_fiat = sale_value - cost_basis - exec_fee
                pnl_percent = (pnl_fiat / cost_basis) * 100 if cost_basis > 0 else 0.0

    success = await database.execute_trade(
        symbol=order.symbol,
        user_id=user_id,
        side=order.side.lower(),
        fiat_currency="USD",
        amount=exec_amount,
        price=exec_price,
        fee=exec_fee,
        pnl_fiat=pnl_fiat,
        pnl_percent=pnl_percent,
        mfe=0.0,
        mae=0.0,
        mode=mode
    )
    if not success:
        raise HTTPException(status_code=400, detail="Trade execution failed. Check wallet balance or position limits.")

    if strategy:
        await strategy.on_order_completed(order.symbol, order.side.lower(), exec_amount, exec_price, success, label="MANUAL ORDER")

    return {"status": "success", "message": "Manual order executed.", "price": exec_price}

class BacktestRequest(BaseModel):
    symbol: str
    interval: str = "1h"
    limit: int = 2000

@app.post("/api/backtest/run")
async def run_backtest_endpoint(req: BacktestRequest, user_id: int = Depends(auth.get_current_user)):
    from backtest import run_backtest
    config = await database.get_bot_config(user_id)
    result = await run_backtest(req.symbol, req.interval, req.limit, config)
    if not result:
        raise HTTPException(status_code=400, detail="Not enough data to run backtest")
    success = await database.insert_backtest_result(result, user_id)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to save backtest result")
    return {"status": "success", "result": result}

@app.get("/api/backtest/latest")
async def get_latest_backtest(user_id: int = Depends(auth.get_current_user)):
    from fastapi import HTTPException
    import aiosqlite
    async with aiosqlite.connect(database.DB_FILE) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute('SELECT * FROM backtest_results WHERE is_mock = 0 AND user_id = ? ORDER BY timestamp DESC LIMIT 1', (user_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return dict(row)

@app.get("/api/report/summary")
async def get_report_summary(request: Request, user_id: int = Depends(auth.get_current_user)):
    try:
        from llm_report import generate_system_summary
        ge = getattr(request.app.state, "global_engine", None)
        strategy = ge.user_engines.get(user_id) if ge else None
        report_md = await generate_system_summary(strategy, user_id=user_id)
        return {"status": "success", "report": report_md}
    except Exception as e:
        logger.error(f"Error generating summary: {e}")
        return {"status": "error", "message": f"Server error: {str(e)}"}

@app.get("/api/report/suggestions")
async def get_report_suggestions(request: Request, user_id: int = Depends(auth.get_current_user)):
    try:
        from llm_report import generate_trade_suggestions
        ge = getattr(request.app.state, "global_engine", None)
        strategy = ge.user_engines.get(user_id) if ge else None
        report_md = await generate_trade_suggestions(strategy, user_id=user_id)
        return {"status": "success", "report": report_md}
    except Exception as e:
        logger.error(f"Error generating AI suggestions: {e}")
        return {"status": "error", "message": f"Server error: {str(e)}"}
