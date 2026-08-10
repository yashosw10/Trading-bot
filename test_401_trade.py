import asyncio
from loguru import logger
import database
from order_manager import OrderManager
from models import TradeSignal, TickerData
import exchange
import httpx

async def main():
    logger.info("Setting up Mock 401 Test...")
    
    # Mock DB
    original_get_bot_config = database.get_bot_config
    original_get_balance = database.get_balance
    original_update_bot_config = database.update_bot_config
    
    paused_state = [False]
    async def mock_get_bot_config(*args, **kwargs):
        return {"mode": "live", "fee_rate": 0.001, "slippage_rate": 0.0005, "trade_alerts_enabled": True}
    async def mock_get_balance(*args, **kwargs):
        return 100000.0
    async def mock_update_bot_config(config, user_id):
        if "is_paused" in config:
            paused_state[0] = config["is_paused"]
            logger.info(f"[DB MOCK] Set is_paused = {config['is_paused']}")
        return True
    
    database.get_bot_config = mock_get_bot_config
    database.get_balance = mock_get_balance
    database.update_bot_config = mock_update_bot_config
    
    original_place_order = exchange.CoinDCXClient.place_order
    async def mock_place_order(self, *args, **kwargs):
        logger.info("Mocking 401 Unauthorized Response from CoinDCX...")
        request = httpx.Request("POST", "https://api.coindcx.com/exchange/v1/orders/create")
        response = httpx.Response(401, request=request, json={"error": "Unauthorized API Key"})
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)
    exchange.CoinDCXClient.place_order = mock_place_order
    
    try:
        q = asyncio.Queue()
        om = OrderManager(order_queue=q, user_id=1)
        
        shutdown = asyncio.Event()
        t = asyncio.create_task(om.start(shutdown))
        
        signal = TradeSignal(symbol="BTC/USDT", side="buy", amount=0.01, fiat_currency="USD", mode_override="live")
        ticker = TickerData(symbol="BTC/USDT", price_usd=60000.0, price_inr=5000000.0, price_eur=55000.0, volume=100.0, timestamp="2023-10-10T10:00:00Z")
        
        await q.put((signal, ticker))
        await asyncio.sleep(2)
        shutdown.set()
        await t
        
        logger.info(f"Final DB is_paused state: {paused_state[0]}")
        
    finally:
        exchange.CoinDCXClient.place_order = original_place_order
        database.get_bot_config = original_get_bot_config
        database.get_balance = original_get_balance
        database.update_bot_config = original_update_bot_config

if __name__ == "__main__":
    asyncio.run(main())
