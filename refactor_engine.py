import re

with open('strategy.py', 'r', encoding='utf-8') as f:
    code = f.read()

# Make StrategyEngine user-aware
code = code.replace(
    "def __init__(self, data_queue: asyncio.Queue, order_queue: asyncio.Queue):",
    "def __init__(self, data_queue: asyncio.Queue, order_queue: asyncio.Queue, user_id: int):"
)
code = code.replace(
    "self.fiat_currency = 'USD'",
    "self.fiat_currency = 'USD'\n        self.user_id = user_id"
)

# Update database calls to use self.user_id
db_calls = [
    ("await database.get_bot_config()", "await database.get_bot_config(self.user_id)"),
    ("await database.get_position(symbol, mode=active_mode)", "await database.get_position(symbol, self.user_id, mode=active_mode)"),
    ("await database.get_all_positions(mode=active_mode)", "await database.get_all_positions(self.user_id, mode=active_mode)"),
    ("await database.get_balance(self.fiat_currency, mode=active_mode)", "await database.get_balance(self.fiat_currency, self.user_id, mode=active_mode)"),
    ("await database.upsert_strategy_state(symbol, json.dumps(st.to_dict()))", "await database.upsert_strategy_state(symbol, json.dumps(st.to_dict()), self.user_id)"),
    ("await database.get_all_strategy_states()", "await database.get_all_strategy_states(self.user_id)"),
    ("await database.get_balance('USD', mode=active_mode)", "await database.get_balance('USD', self.user_id, mode=active_mode)"),
    ("await database.get_balance('INR', mode=active_mode)", "await database.get_balance('INR', self.user_id, mode=active_mode)"),
    ("await database.get_balance('EUR', mode=active_mode)", "await database.get_balance('EUR', self.user_id, mode=active_mode)"),
]
for old, new in db_calls:
    code = code.replace(old, new)

with open('strategy_user.py', 'w', encoding='utf-8') as f:
    f.write(code)

with open('order_manager.py', 'r', encoding='utf-8') as f:
    om_code = f.read()

# Make OrderManager user-aware
om_code = om_code.replace(
    "def __init__(self, order_queue: asyncio.Queue, broadcast_cb=None, on_order_completed=None):",
    "def __init__(self, order_queue: asyncio.Queue, broadcast_cb=None, on_order_completed=None, user_id: int = 1):"
)
om_code = om_code.replace(
    "self.on_order_completed = on_order_completed",
    "self.on_order_completed = on_order_completed\n        self.user_id = user_id"
)

om_db_calls = [
    ("await database.execute_trade(", "await database.execute_trade("), # handled manually below
    ("await database.get_bot_config()", "await database.get_bot_config(self.user_id)"),
]
for old, new in om_db_calls:
    om_code = om_code.replace(old, new)

# manual replace for execute_trade signature
om_code = re.sub(
    r'await database\.execute_trade\(\n\s*symbol=symbol,\n\s*side=side,\n\s*fiat_currency=fiat_currency,\n\s*amount=amount,\n\s*price=price,\n\s*fee=fee,\n\s*pnl_fiat=pnl_fiat,\n\s*pnl_percent=pnl_percent,\n\s*mfe=mfe,\n\s*mae=mae,\n\s*mode=mode\n\s*\)',
    r'await database.execute_trade(\n                            symbol=symbol,\n                            side=side,\n                            fiat_currency=fiat_currency,\n                            amount=amount,\n                            price=price,\n                            fee=fee,\n                            user_id=self.user_id,\n                            pnl_fiat=pnl_fiat,\n                            pnl_percent=pnl_percent,\n                            mfe=mfe,\n                            mae=mae,\n                            mode=mode\n                        )',
    om_code
)

with open('order_manager_user.py', 'w', encoding='utf-8') as f:
    f.write(om_code)
