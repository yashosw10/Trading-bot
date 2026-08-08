import re

with open('api.py', 'r') as f:
    code = f.read()

# 1. Remove X-API-Key middleware
code = re.sub(r'@app\.middleware\("http"\)\nasync def check_api_key.*?\n        return await call_next\(request\)\n\n', '', code, flags=re.DOTALL)

# 2. Add auth imports
auth_imports = """
import auth
from fastapi import Depends
"""
code = code.replace("from loguru import logger", "from loguru import logger\n" + auth_imports)

# 3. Inject auth routes
auth_routes = """
from pydantic import BaseModel
class AuthRequest(BaseModel):
    email: str
    password: str

@app.post("/api/auth/register")
async def register(req: AuthRequest):
    from fastapi import HTTPException
    existing = await database.get_user_by_email(req.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    pwd_hash = auth.get_password_hash(req.password)
    user_id = await database.create_user(req.email, pwd_hash)
    token = auth.create_access_token({"sub": str(user_id)})
    return {"status": "success", "token": token, "user_id": user_id}

@app.post("/api/auth/login")
async def login(req: AuthRequest):
    from fastapi import HTTPException
    user = await database.get_user_by_email(req.email)
    if not user or not auth.verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = auth.create_access_token({"sub": str(user["id"])})
    return {"status": "success", "token": token, "user_id": user["id"]}

@app.get("/api/auth/me")
async def get_me(user_id: int = Depends(auth.get_current_user)):
    return {"user_id": user_id}

"""
code = auth_routes + code

# 4. Add user_id dependency and parameter to endpoints
endpoints_to_protect = [
    ("async def add_funds(req: AddFundsRequest, request: Request):", "async def add_funds(req: AddFundsRequest, request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_balances():", "async def get_balances(user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_positions():", "async def get_positions(user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_get_total_profit(currency: str = \"USD\"):", "async def api_get_total_profit(currency: str = \"USD\", user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_invested():", "async def get_invested(user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_trades():", "async def get_trades(user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_get_macro_regimes(request: Request):", "async def api_get_macro_regimes(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_post_macro_regimes_refresh(request: Request):", "async def api_post_macro_regimes_refresh(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_get_volume_profiles(request: Request):", "async def api_get_volume_profiles(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_get_config(request: Request):", "async def api_get_config(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def api_put_config(config: dict, request: Request):", "async def api_put_config(config: dict, request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def kill_bot(request: Request):", "async def kill_bot(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def pause_bot():", "async def pause_bot(user_id: int = Depends(auth.get_current_user)):"),
    ("async def resume_bot(request: Request):", "async def resume_bot(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def test_telegram():", "async def test_telegram(user_id: int = Depends(auth.get_current_user)):"),
    ("async def manual_order(order: OrderRequest, request: Request):", "async def manual_order(order: OrderRequest, request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def run_backtest_endpoint(req: BacktestRequest):", "async def run_backtest_endpoint(req: BacktestRequest, user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_latest_backtest():", "async def get_latest_backtest(user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_report_summary(request: Request):", "async def get_report_summary(request: Request, user_id: int = Depends(auth.get_current_user)):"),
    ("async def get_report_suggestions(request: Request):", "async def get_report_suggestions(request: Request, user_id: int = Depends(auth.get_current_user)):"),
]

for old, new in endpoints_to_protect:
    code = code.replace(old, new)

# 5. Fix database calls to pass user_id
db_calls = [
    ("await database.get_bot_config()", "await database.get_bot_config(user_id)"),
    ("await database.get_balance(strategy.fiat_currency, mode=mode)", "await database.get_balance(strategy.fiat_currency, user_id, mode=mode)"),
    ("await database.get_balance('USD', mode=mode)", "await database.get_balance('USD', user_id, mode=mode)"),
    ("await database.get_balance('INR', mode=mode)", "await database.get_balance('INR', user_id, mode=mode)"),
    ("await database.get_balance('EUR', mode=mode)", "await database.get_balance('EUR', user_id, mode=mode)"),
    ("await database.get_balance(currency, mode=mode)", "await database.get_balance(currency, user_id, mode=mode)"),
    ("await database.add_balance('USD', req.amount, mode=mode)", "await database.add_balance('USD', req.amount, user_id, mode=mode)"),
    ("await database.add_balance('INR', req.amount * usd_to_inr, mode=mode)", "await database.add_balance('INR', req.amount * usd_to_inr, user_id, mode=mode)"),
    ("await database.add_balance('EUR', req.amount * usd_to_eur, mode=mode)", "await database.add_balance('EUR', req.amount * usd_to_eur, user_id, mode=mode)"),
    ("await database.add_balance('USD', usd_amount, mode=mode)", "await database.add_balance('USD', usd_amount, user_id, mode=mode)"),
    ("await database.add_balance('EUR', usd_amount * usd_to_eur, mode=mode)", "await database.add_balance('EUR', usd_amount * usd_to_eur, user_id, mode=mode)"),
    ("await database.add_balance('INR', usd_amount * usd_to_inr, mode=mode)", "await database.add_balance('INR', usd_amount * usd_to_inr, user_id, mode=mode)"),
    ("await database.add_balance('INR', req.amount, mode=mode)", "await database.add_balance('INR', req.amount, user_id, mode=mode)"),
    ("await database.add_balance('EUR', req.amount, mode=mode)", "await database.add_balance('EUR', req.amount, user_id, mode=mode)"),
    ("await database.clear_history(mode=mode)", "await database.clear_history(user_id, mode=mode)"),
    ("await database.get_total_profit(currency, mode=mode)", "await database.get_total_profit(currency, user_id, mode=mode)"),
    ("await database.get_24h_pnl(currency, mode=mode)", "await database.get_24h_pnl(currency, user_id, mode=mode)"),
    ("await database.get_all_positions(mode=mode)", "await database.get_all_positions(user_id, mode=mode)"),
    ("await database.update_bot_config(config)", "await database.update_bot_config(config, user_id)"),
    ("await database.update_bot_config({\"is_paused\": 1})", "await database.update_bot_config({\"is_paused\": 1}, user_id)"),
    ("await database.update_bot_config({\"is_paused\": 0})", "await database.update_bot_config({\"is_paused\": 0}, user_id)"),
]

for old, new in db_calls:
    code = code.replace(old, new)

# 6. Trades SQL query update
code = code.replace(
    "SELECT * FROM trades_{_safe_mode(mode)} ORDER BY timestamp DESC LIMIT 50",
    "SELECT * FROM trades_{_safe_mode(mode)} WHERE user_id = ? ORDER BY timestamp DESC LIMIT 50', (user_id,)"
)
code = code.replace(
    "SELECT * FROM backtest_results ORDER BY timestamp DESC LIMIT 1",
    "SELECT * FROM backtest_results WHERE user_id = ? ORDER BY timestamp DESC LIMIT 1', (user_id,)"
)
code = code.replace(
    "SELECT pnl_fiat FROM trades_{_safe_mode(mode)} WHERE pnl_fiat < 0 AND timestamp >= datetime('now', '-7 days')",
    "SELECT pnl_fiat FROM trades_{_safe_mode(mode)} WHERE user_id = ? AND pnl_fiat < 0 AND timestamp >= datetime('now', '-7 days')', (user_id,)"
)

# 7. Add websocket ticket generation and validation
ws_auth = """
import uuid
# In-memory ticket store (in production, use Redis)
ws_tickets = {}

@app.get("/api/ws-ticket")
async def get_ws_ticket(user_id: int = Depends(auth.get_current_user)):
    ticket = str(uuid.uuid4())
    ws_tickets[ticket] = user_id
    # Auto-expire ticket after 60 seconds
    async def expire_ticket():
        await asyncio.sleep(60)
        ws_tickets.pop(ticket, None)
    asyncio.create_task(expire_ticket())
    return {"ticket": ticket}
"""
code = code.replace(
    """@app.get("/api/ws-ticket")
async def get_ws_ticket():
    import uuid
    ticket = str(uuid.uuid4())
    return {"ticket": ticket}""",
    ws_auth
)

with open('api.py', 'w') as f:
    f.write(code)
