import asyncio
from loguru import logger
from fastapi.testclient import TestClient
from api import app, auth
import database
import exchange
import httpx

# Mock auth dependency
async def override_get_current_user():
    return 1
app.dependency_overrides[auth.get_current_user] = override_get_current_user

async def main():
    logger.info("Setting up Mock 401 API Test...")
    
    original_get_bot_config = database.get_bot_config
    
    async def mock_get_bot_config(*args, **kwargs):
        return {"mode": "live"}
    
    database.get_bot_config = mock_get_bot_config
    
    # 2. Mock exchange client
    original_get_balances = exchange.CoinDCXClient.get_balances
    
    async def mock_get_balances(self, *args, **kwargs):
        logger.info("Mocking 401 Unauthorized Response from CoinDCX get_balances...")
        request = httpx.Request("POST", "https://api.coindcx.com/exchange/v1/users/balances")
        response = httpx.Response(401, request=request, json={"error": "Unauthorized API Key"})
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)
        
    exchange.CoinDCXClient.get_balances = mock_get_balances
    
    try:
        client = TestClient(app)
        
        # Test /api/balances
        logger.info("Calling /api/balances...")
        response = client.get("/api/balances")
        logger.info(f"Response Status: {response.status_code}")
        logger.info(f"Response Body: {response.json()}")
        
    finally:
        exchange.CoinDCXClient.get_balances = original_get_balances

if __name__ == "__main__":
    asyncio.run(main())
