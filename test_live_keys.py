import asyncio
import database
import dotenv
from exchange import CoinDCXClient
import os
import sqlite3

dotenv.load_dotenv('.env')

async def main():
    await database.init_db()
    
    # 0. Ensure user 1 exists in bot_config
    conn = sqlite3.connect('paper_trading.db')
    row = conn.execute("SELECT * FROM bot_config WHERE user_id = 1").fetchone()
    if not row:
        conn.execute("INSERT INTO bot_config (user_id) VALUES (1)")
        conn.commit()
    conn.close()
    
    # 1. Update bot config with mock keys
    success = await database.update_bot_config({"coindcx_api_key": "mock_live_key", "coindcx_api_secret": "mock_live_secret", "mode": "live"}, 1)
    print(f"Update config success: {success}")
    
    # 2. Fetch config as order_manager or api.py would
    config = await database.get_bot_config(1)
    
    # 3. Instantiate CoinDCXClient (this is what the live path does)
    client = CoinDCXClient(config.get("coindcx_api_key"), config.get("coindcx_api_secret"))
    
    print(f"Client instantiated with key: {client.api_key} and secret: {client.api_secret}")
    
    # Prove that the DB stores ciphertext
    conn = sqlite3.connect('paper_trading.db')
    row = conn.execute("SELECT coindcx_api_key_enc, coindcx_api_secret_enc FROM bot_config WHERE user_id = 1").fetchone()
    print(f"DB Row - Encrypted Key: {row[0]}")
    print(f"DB Row - Encrypted Secret: {row[1]}")
    conn.close()
    
    # Test api.py GET masking logic
    import api
    # mock a request
    class MockApp:
        state = type('obj', (object,), {'global_engine': None})
    class MockRequest:
        app = MockApp()
    
    masked_config = await api.api_get_config(MockRequest(), user_id=1)
    print(f"Masked API Key: {masked_config.get('coindcx_api_key')}")
    print(f"Masked Secret Key: {masked_config.get('coindcx_api_secret')}")

if __name__ == "__main__":
    asyncio.run(main())
