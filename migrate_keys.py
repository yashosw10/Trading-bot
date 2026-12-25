import sqlite3
import os
from cryptography.fernet import Fernet
import dotenv

dotenv.load_dotenv('.env')

DB_FILE = 'paper_trading.db'

def patch_and_migrate():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    
    # 1. Patch the table if necessary
    try:
        cursor.execute("ALTER TABLE bot_config ADD COLUMN coindcx_api_key_enc TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass
        
    try:
        cursor.execute("ALTER TABLE bot_config ADD COLUMN coindcx_api_secret_enc TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    # 2. Migrate existing .env keys to user_id = 1
    master_key = os.getenv("MASTER_ENCRYPTION_KEY")
    if not master_key:
        print("Error: MASTER_ENCRYPTION_KEY missing")
        return
        
    cipher = Fernet(master_key.encode())
    
    old_api_key = os.getenv("COINDCX_API_KEY", "")
    old_api_secret = os.getenv("COINDCX_API_SECRET", "")
    
    if old_api_key and old_api_secret:
        enc_key = cipher.encrypt(old_api_key.encode()).decode()
        enc_secret = cipher.encrypt(old_api_secret.encode()).decode()
        
        # Check if user 1 exists in bot_config
        cursor.execute("SELECT user_id FROM bot_config WHERE user_id = 1")
        if cursor.fetchone():
            cursor.execute("UPDATE bot_config SET coindcx_api_key_enc = ?, coindcx_api_secret_enc = ? WHERE user_id = 1", 
                          (enc_key, enc_secret))
            print("Successfully migrated existing .env keys for user_id = 1.")
        else:
            print("No bot_config found for user_id = 1. Run the bot first to initialize it.")
    else:
        print("No existing COINDCX_API_KEY/SECRET found in .env to migrate.")
        
    conn.commit()
    conn.close()

if __name__ == "__main__":
    patch_and_migrate()
