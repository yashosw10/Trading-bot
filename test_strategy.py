import asyncio
import sys
import sqlite3
import json

async def run_test():
    from database import init_db, DB_FILE
    await init_db()

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO users (email, password_hash, is_verified) VALUES ('test_strat@test.com', 'hash', 1)")
    conn.commit()
    cursor.execute("SELECT id FROM users WHERE email='test_strat@test.com'")
    user_id = cursor.fetchone()[0]
    
    cursor.execute("INSERT OR IGNORE INTO bot_config (user_id, is_paused, tp_tranche_1_pct) VALUES (?, ?, ?)", (user_id, 1, 100))
    # SET is_paused = 1!
    cursor.execute("UPDATE bot_config SET is_paused = 1 WHERE user_id = ?", (user_id,))
    conn.commit()

    from database import add_balance, execute_trade
    await add_balance('USD', 100000.0, user_id, mode='paper')
    # Manually insert a position to simulate an open trade
    await execute_trade(
        symbol='BTC/USDT',
        side='buy',
        fiat_currency='USD',
        amount=1.0,
        price=60000.0,
        fee=0.0,
        user_id=user_id,
        mode='paper'
    )

    from strategy import StrategyEngine
    from models import TickerData

    data_queue = asyncio.Queue()
    order_queue = asyncio.Queue()
    shutdown_event = asyncio.Event()

    engine = StrategyEngine(user_id=user_id, data_queue=data_queue, order_queue=order_queue)
    engine_task = asyncio.create_task(engine.start(shutdown_event))
    
    await asyncio.sleep(1) # Let engine boot and hydrate states
    
    # State should be hydrated
    st = engine.states.get('BTC/USDT')
    print("Hydrated state:", "Exists" if st else "None")
    print("Initial amount:", st.position_amount if st else 0)
    
    # Send a ticker that hits TP (e.g. 70000)
    print("Sending Ticker at 70000 to trigger TP...")
    # Base entry is 60000. Grid is 0.015. So 1+0.03 = 61800. 70000 is way above TP.
    ticker = TickerData(symbol='BTC/USDT', price_usd=70000.0, price_inr=6000000.0, price_eur=65000.0, timestamp=1)
    
    # Normally GlobalEngine dispatches. We will dispatch manually to simulate database.get_active_users returning the paused user.
    from database import get_active_users
    active = await get_active_users()
    print("Active users (should include our paused user):", user_id in active)
    
    await data_queue.put(ticker)
    
    try:
        signal, _ = await asyncio.wait_for(order_queue.get(), timeout=2.0)
        print(f"SIGNAL FIRED! Side: {signal.side}, Reason: {signal.label}")
    except asyncio.TimeoutError:
        print("NO SIGNAL FIRED.")

    # Now verify no base order opens
    print("Testing base order...")
    # Send ticker for ETH/USDT which has no position
    ticker2 = TickerData(symbol='ETH/USDT', price_usd=2000.0, price_inr=160000.0, price_eur=1800.0, timestamp=2)
    # Put 50 tickers to bypass the BB_PERIOD requirement
    for _ in range(50):
        await data_queue.put(ticker2)
        
    try:
        signal, _ = await asyncio.wait_for(order_queue.get(), timeout=2.0)
        print(f"BASE ORDER FIRED! Side: {signal.side}")
    except asyncio.TimeoutError:
        print("NO BASE ORDER FIRED (Correct!).")
    
    shutdown_event.set()
    await engine_task

if __name__ == "__main__":
    asyncio.run(run_test())
