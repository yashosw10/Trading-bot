import asyncio
import sys
import sqlite3
import json

async def run_test():
    from database import init_db, DB_FILE
    await init_db()

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO users (email, password_hash, is_verified) VALUES ('test_strat2@test.com', 'hash', 1)")
    conn.commit()
    cursor.execute("SELECT id FROM users WHERE email='test_strat2@test.com'")
    user_id = cursor.fetchone()[0]
    
    cursor.execute("INSERT OR IGNORE INTO bot_config (user_id, is_paused, tp_tranche_1_pct) VALUES (?, ?, ?)", (user_id, 1, 100))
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

    # Hydrate strategy_states
    from strategy import SymbolState
    st = SymbolState()
    st.position_amount = 1.0
    st.avg_entry = 60000.0
    st.dca_layer = 1
    st.total_invested = 60000.0
    st.last_buy_price = 60000.0
    st.entry_grid = 0.015
    # Insert some dummy candles so it bypasses BB_PERIOD requirement
    from models import TickerData
    st.candles = [{'close': 60000} for _ in range(21)]
    
    from database import upsert_strategy_state
    await upsert_strategy_state('BTC/USDT', json.dumps(st.to_dict()), user_id)

    from strategy import StrategyEngine

    data_queue = asyncio.Queue()
    order_queue = asyncio.Queue()
    shutdown_event = asyncio.Event()

    engine = StrategyEngine(user_id=user_id, data_queue=data_queue, order_queue=order_queue)
    engine_task = asyncio.create_task(engine.start(shutdown_event))
    
    await asyncio.sleep(1) # Let engine boot and hydrate states
    
    # State should be hydrated
    st_hydrated = engine.states.get('BTC/USDT')
    print("Hydrated state exists:", st_hydrated is not None)
    print("Initial position_amount:", st_hydrated.position_amount if st_hydrated else 0)
    print("Initial avg_entry:", st_hydrated.avg_entry if st_hydrated else 0)
    
    # Send a ticker that hits TP (e.g. 70000)
    print("Sending Ticker at 70000 to trigger TP...")
    # Base entry is 60000. Grid is 0.015. So TP1 requires ~61800 (60000 * 1.03 roughly? wait, target_multiplier = 1 + max(0.015, grid) which is 1.015).
    # 70000 is way above TP.
    # Send 25 tickers 60 seconds apart to form 25 closed candles!
    for i in range(25):
        t = TickerData(symbol='BTC/USDT', price_usd=70000.0, price_inr=6000000.0, price_eur=65000.0, timestamp=1 + (i * 60))
        await data_queue.put(t)
    
    try:
        signal, _ = await asyncio.wait_for(order_queue.get(), timeout=2.0)
        print(f"SIGNAL FIRED! Side: {signal.side}, Reason: {getattr(signal, 'label', '')}")
    except asyncio.TimeoutError:
        print("NO SIGNAL FIRED.")

    # Now verify no base order opens
    print("Testing base order...")
    for i in range(50):
        t2 = TickerData(symbol='ETH/USDT', price_usd=2000.0, price_inr=160000.0, price_eur=1800.0, timestamp=2 + (i * 60))
        await data_queue.put(t2)
        
    try:
        signal, _ = await asyncio.wait_for(order_queue.get(), timeout=2.0)
        print(f"BASE ORDER FIRED! Side: {signal.side}")
    except asyncio.TimeoutError:
        print("NO BASE ORDER FIRED (Correct!).")
    
    shutdown_event.set()
    await engine_task

if __name__ == "__main__":
    asyncio.run(run_test())
