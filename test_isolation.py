import asyncio
import httpx
from httpx import ASGITransport
import uuid

# We will test against the FastAPI app directly using ASGITransport
from api import app
from auth import create_access_token

async def test_isolation():
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver", headers={"X-API-Key": "liquidglass-secure-token-9988"}) as client:
        # Create users
        email1 = f"user1_{uuid.uuid4()}@test.com"
        email2 = f"user2_{uuid.uuid4()}@test.com"
        
        # Register User 1
        res1 = await client.post("/api/auth/register", json={"email": email1, "password": "password123"})
        data1 = res1.json()
        user_id1 = data1["user_id"]
        token1 = create_access_token({"sub": str(user_id1)})
        
        # Register User 2
        res2 = await client.post("/api/auth/register", json={"email": email2, "password": "password123"})
        data2 = res2.json()
        user_id2 = data2["user_id"]
        token2 = create_access_token({"sub": str(user_id2)})
        
        print(f"User 1: {user_id1}, User 2: {user_id2}")
        
        # Give User 1 some funds
        headers1 = {"Authorization": f"Bearer {token1}"}
        await client.post("/api/add-funds", json={"currency": "USD", "amount": 5000}, headers=headers1)
        
        # Give User 2 some funds
        headers2 = {"Authorization": f"Bearer {token2}"}
        await client.post("/api/add-funds", json={"currency": "USD", "amount": 15000}, headers=headers2)
        
        # Get balances
        bal1 = await client.get("/api/balances", headers=headers1)
        bal2 = await client.get("/api/balances", headers=headers2)
        
        usd1 = bal1.json().get("USD", 0)
        usd2 = bal2.json().get("USD", 0)
        
        print(f"User 1 USD Balance: {usd1}")
        print(f"User 2 USD Balance: {usd2}")
        
        assert usd1 == 5000.0, "User 1 isolation failed"
        assert usd2 == 15000.0, "User 2 isolation failed"
        
        print("ISOLATION TEST PASSED: Each user has private balances!")

if __name__ == "__main__":
    asyncio.run(test_isolation())
