import sqlite3

def patch_db():
    conn = sqlite3.connect('database.db')
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE bot_config ADD COLUMN coindcx_api_key_enc TEXT DEFAULT ''")
    except sqlite3.OperationalError as e:
        print("Column coindcx_api_key_enc may already exist:", e)
    
    try:
        cursor.execute("ALTER TABLE bot_config ADD COLUMN coindcx_api_secret_enc TEXT DEFAULT ''")
    except sqlite3.OperationalError as e:
        print("Column coindcx_api_secret_enc may already exist:", e)

    conn.commit()
    conn.close()
    print("Database patched successfully.")

if __name__ == "__main__":
    patch_db()
