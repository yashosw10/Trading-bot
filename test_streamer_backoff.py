import asyncio
import httpx
from loguru import logger
from streamer import Streamer
import database

async def main():
    logger.info("Setting up Streamer Backoff Test...")
    
    # We will mock fetch_coindcx_async to return different things in sequence
    q = asyncio.Queue()
    streamer = Streamer(queue=q)
    
    # Mock database active symbols so the loop tries to run
    original_get_active = database.get_all_active_symbols
    async def mock_get_active():
        return ["BTC/USDT"]
    database.get_all_active_symbols = mock_get_active
    
    call_count = 0
    
    async def mock_fetch(client):
        nonlocal call_count
        call_count += 1
        
        if call_count == 1:
            logger.info("MOCK: Triggering ConnectTimeout")
            raise httpx.ConnectTimeout("Mocked Connect Timeout")
        elif call_count == 2:
            logger.info("MOCK: Triggering 500 HTTPError")
            req = httpx.Request("GET", "https://api.coindcx.com")
            resp = httpx.Response(500, request=req)
            raise httpx.HTTPStatusError("Internal Server Error", request=req, response=resp)
        else:
            logger.info("MOCK: Returning 200 OK")
            return 200, [{"market": "BTCUSDT", "last_price": "60000.0"}]
            
    streamer.fetch_coindcx_async = mock_fetch
    
    # To observe backoff_time, we will just patch asyncio.wait_for to log what the timeout was!
    original_wait_for = asyncio.wait_for
    
    async def mock_wait_for(fut, timeout=None):
        if timeout is not None:
            # We only care about the backoff sleep wait_for
            if timeout >= 5.0:
                logger.info(f"Streamer loop is waiting/backing off for {timeout} seconds...")
                # return immediately to speed up test
                raise asyncio.TimeoutError()
        return await original_wait_for(fut, timeout=timeout)
        
    asyncio.wait_for = mock_wait_for
    
    shutdown = asyncio.Event()
    t = asyncio.create_task(streamer.start(shutdown))
    
    # Wait for the 3 iterations to happen
    await asyncio.sleep(0.5)
    
    shutdown.set()
    await t
    
    database.get_all_active_symbols = original_get_active
    asyncio.wait_for = original_wait_for
    logger.info("Test complete.")

if __name__ == "__main__":
    asyncio.run(main())
