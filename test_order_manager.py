import asyncio
import sys
import sqlite3
import os

async def run_test():
    from database import init_db, get_balance, get_position, DB_FILE
    await init_db()

    # Create dummy user if not exists
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO users (email, password_hash, is_verified) VALUES ('test@test.com', 'hash', 1)")
    conn.commit()
    cursor.execute("SELECT id FROM users WHERE email='test@test.com'")
    user_id = cursor.fetchone()[0]
    
    cursor.execute("INSERT OR IGNORE INTO bot_config (user_id) VALUES (?)", (user_id,))
    conn.commit()
    
    # Add fake balance
    from database import add_balance
    await add_balance('USD', 100000.0, user_id, mode='paper')

    from order_manager import OrderManager
    from models import TradeSignal, TickerData

    order_queue = asyncio.Queue()
    shutdown_event = asyncio.Event()

    om = OrderManager(order_queue=order_queue, broadcast_cb=None, on_order_completed=None, user_id=user_id)
    om_task = asyncio.create_task(om.start(shutdown_event))

    # Send BUY signal
    print("Sending BUY signal...")
    signal_buy = TradeSignal(symbol='BTC/USDT', side='buy', amount=0.5, fiat_currency='USD', mode_override='paper')
    ticker = TickerData(symbol='BTC/USDT', price_usd=60000.0, price_inr=5000000.0, price_eur=55000.0, timestamp=1)
    await order_queue.put((signal_buy, ticker))

    await asyncio.sleep(2) # Let it process

    # Check position
    pos = await get_position('BTC/USDT', user_id, mode='paper')
    print("Position after BUY:", pos)
    
    # Send SELL signal
    print("Sending SELL signal (half amount)...")
    signal_sell = TradeSignal(symbol='BTC/USDT', side='sell', amount=0.25, fiat_currency='USD', mode_override='paper')
    ticker_sell = TickerData(symbol='BTC/USDT', price_usd=70000.0, price_inr=6000000.0, price_eur=65000.0, timestamp=2)
    await order_queue.put((signal_sell, ticker_sell))
    
    await asyncio.sleep(2)
    
    pos_after_sell = await get_position('BTC/USDT', user_id, mode='paper')
    print("Position after SELL:", pos_after_sell)

    shutdown_event.set()
    await om_task
    
if __name__ == "__main__":
    asyncio.run(run_test())
