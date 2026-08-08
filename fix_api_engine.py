import re

with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()

old_lifespan = r"streamer = Streamer\(queue=data_queue, symbol='BTC/USDT', broadcast_cb=broadcast_ws\)\s+strategy = StrategyEngine\(data_queue=data_queue, order_queue=order_queue\)\s+strategy\.fiat_currency = 'USD' \s+order_manager = OrderManager\(order_queue=order_queue, broadcast_cb=broadcast_ws, \n?on_order_completed=strategy\.on_order_completed\)\s+# Attach to app state so we can access them later if needed\s+app\.state\.strategy_engine = strategy\s+app\.state\.streamer = streamer\s+app\.state\.streamer_task = asyncio\.create_task\(streamer\.start\(shutdown_event\)\)\s+app\.state\.strategy_task = asyncio\.create_task\(strategy\.start\(shutdown_event\)\)\s+app\.state\.order_task\s+= asyncio\.create_task\(order_manager\.start\(shutdown_event\)\)"

new_lifespan = """from global_engine import GlobalEngine
    streamer = Streamer(queue=data_queue, symbol='BTC/USDT', broadcast_cb=broadcast_ws)
    global_engine = GlobalEngine(data_queue=data_queue, broadcast_ws=broadcast_ws)
    
    app.state.global_engine = global_engine
    app.state.streamer = streamer
    app.state.streamer_task = asyncio.create_task(streamer.start(shutdown_event))
    app.state.global_engine_task = asyncio.create_task(global_engine.start(shutdown_event))"""

code = re.sub(old_lifespan, new_lifespan, code, flags=re.MULTILINE|re.DOTALL)

# Fix API endpoints that read app.state.strategy_engine
code = code.replace(
    "strategy = getattr(request.app.state, \"strategy_engine\", None)",
    "ge = getattr(request.app.state, \"global_engine\", None)\n    strategy = ge.user_engines.get(user_id) if ge else None"
)
code = code.replace(
    "strategy = getattr(request.app.state, 'strategy_engine', None)",
    "ge = getattr(request.app.state, \"global_engine\", None)\n    strategy = ge.user_engines.get(user_id) if ge else None"
)
code = code.replace(
    "strategy = request.app.state.strategy_engine",
    "ge = request.app.state.global_engine\n    strategy = ge.user_engines.get(user_id) if ge else None\n    if not strategy: return {'status': 'error', 'message': 'Engine not started'}"
)
code = code.replace(
    "app.state.strategy_engine.bot_halted = True",
    "ge = request.app.state.global_engine\n    strategy = ge.user_engines.get(user_id) if ge else None\n    if strategy: strategy.bot_halted = True"
)
code = code.replace(
    "app.state.strategy_engine.is_panic_selling = True",
    "if strategy: strategy.is_panic_selling = True"
)

with open('api.py', 'w', encoding='utf-8') as f:
    f.write(code)
