import asyncio
from models import TradeSignal, TickerData
from order_manager import OrderManager
import database
from datetime import datetime, timezone
import dotenv
import sqlite3

dotenv.load_dotenv('.env')

async def main():
    await database.init_db()
    queue = asyncio.Queue()
    
    # 1. Update bot config to have some mock encrypted keys to ensure decrypt works
    await database.update_bot_config({"coindcx_api_key": "dummy_key", "coindcx_api_secret": "dummy_secret"}, 1)
    
    # 2. Add sufficient balance for the trade
    await database.set_balance("USD", 10000.0, 1, mode="paper")
    
    manager = OrderManager(queue, user_id=1)
    shutdown = asyncio.Event()
    
    # Start manager task
    task = asyncio.create_task(manager.start(shutdown))
    
    ticker = TickerData(symbol="BTC/USDT", price_usd=60000, price_inr=5000000, price_eur=55000, timestamp=datetime.now(timezone.utc))
    signal = TradeSignal(symbol="BTC/USDT", side="buy", fiat_currency="USD", amount=0.01, mode_override="paper")
    
    print("Submitting paper trade signal...")
    await queue.put((signal, ticker))
    
    # Wait for processing
    await asyncio.sleep(2)
    shutdown.set()
    await task
    
    print("Checking DB for executed trade...")
    conn = sqlite3.connect('paper_trading.db')
    trades = conn.execute("SELECT symbol, side, amount, price FROM trades_paper WHERE user_id = 1 ORDER BY timestamp DESC LIMIT 1").fetchall()
    if trades:
        print(f"Success! Trade recorded: {trades[0]}")
    else:
        print("Error: Trade not recorded!")
    conn.close()

if __name__ == "__main__":
    asyncio.run(main())
