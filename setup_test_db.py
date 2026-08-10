import asyncio
import database
import sqlite3

async def main():
    async with database.get_db_conn() as db:
        # Create user 1 config if not exists
        await db.execute('INSERT OR IGNORE INTO bot_config (user_id, mode, is_paused) VALUES (1, "live", 0)')
        await db.execute('UPDATE bot_config SET mode="live", is_paused=0 WHERE user_id=1')
        
    await database.set_balance("USD", 100000.0, mode="live", user_id=1)

if __name__ == "__main__":
    asyncio.run(main())
