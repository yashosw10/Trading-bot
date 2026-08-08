import asyncio
import aiosqlite
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def migrate():
    db_file = 'paper_trading.db'
    async with aiosqlite.connect(db_file) as db:
        # Create users table
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Check if admin user exists, else create
        cursor = await db.execute("SELECT id FROM users WHERE id = 1")
        if not await cursor.fetchone():
            # Dummy hash for admin
            await db.execute("INSERT INTO users (id, email, password_hash) VALUES (1, 'admin@tradingbot.local', 'dummy_hash')")
        
        # 1. bot_config
        try:
            await db.execute("ALTER TABLE bot_config ADD COLUMN user_id INTEGER DEFAULT 1")
            await db.execute('''
                CREATE TABLE bot_config_new (
                    user_id INTEGER PRIMARY KEY,
                    daily_loss_limit REAL DEFAULT 5.0,
                    max_drawdown_pct REAL DEFAULT 15.0,
                    max_position_size REAL DEFAULT 100.0,
                    max_open_positions INTEGER DEFAULT 3,
                    mode TEXT DEFAULT 'paper',
                    is_paused BOOLEAN DEFAULT 0,
                    telegram_bot_token TEXT DEFAULT '',
                    telegram_chat_id TEXT DEFAULT '',
                    trade_alerts_enabled BOOLEAN DEFAULT 1,
                    daily_summary_enabled BOOLEAN DEFAULT 0,
                    symbols TEXT DEFAULT 'BTC/USDT,ETH/USDT,BNB/USDT,SOL/USDT,XRP/USDT',
                    fee_rate REAL DEFAULT 0.001,
                    slippage_rate REAL DEFAULT 0.0005,
                    base_order REAL DEFAULT 100.0,
                    volume_multiplier REAL DEFAULT 1.35,
                    max_dca_layers INTEGER DEFAULT 4,
                    per_trade_stop_pct REAL DEFAULT 8.0,
                    rsi_entry_gate REAL DEFAULT 40.0,
                    grid_tight REAL DEFAULT 3.0,
                    grid_wide REAL DEFAULT 5.0,
                    tp_tranche_1_pct REAL DEFAULT 40.0,
                    tp_tranche_2_pct REAL DEFAULT 35.0,
                    auto_tune_enabled BOOLEAN DEFAULT 0,
                    llm_api_key TEXT DEFAULT '',
                    updated_at TEXT DEFAULT (datetime('now'))
                )
            ''')
            await db.execute("INSERT OR IGNORE INTO bot_config_new (user_id) SELECT 1 FROM bot_config LIMIT 1")
            await db.execute("UPDATE bot_config_new SET daily_loss_limit = (SELECT daily_loss_limit FROM bot_config LIMIT 1) WHERE user_id = 1")
            
            # Since the structure is huge, it's easier to just insert with all columns by fetching from bot_config
            cursor = await db.execute("SELECT * FROM bot_config LIMIT 1")
            row = await cursor.fetchone()
            if row:
                cols = [description[0] for description in cursor.description]
                # Filter out 'id', keep 'user_id' which is 1
                filtered_cols = [c for c in cols if c != 'id' and c != 'user_id']
                if filtered_cols:
                    col_str = ', '.join(filtered_cols)
                    await db.execute(f"UPDATE bot_config_new SET ({col_str}) = (SELECT {col_str} FROM bot_config LIMIT 1) WHERE user_id = 1")
                    
            await db.execute("DROP TABLE bot_config")
            await db.execute("ALTER TABLE bot_config_new RENAME TO bot_config")
            logger.info("Migrated bot_config")
        except Exception as e:
            logger.info(f"bot_config likely already migrated: {e}")

        # Recreate Wallet and Positions with composite keys
        for mode in ['paper', 'live']:
            for table, cols in [
                (f'wallet_{mode}', 'user_id INTEGER, currency TEXT, balance REAL, PRIMARY KEY (user_id, currency)'),
                (f'positions_{mode}', 'user_id INTEGER, symbol TEXT, amount REAL, average_price_usd REAL, average_price_inr REAL, average_price_eur REAL, PRIMARY KEY (user_id, symbol)')
            ]:
                try:
                    await db.execute(f"SELECT user_id FROM {table} LIMIT 1")
                except:
                    await db.execute(f"CREATE TABLE {table}_new ({cols})")
                    if 'wallet' in table:
                        await db.execute(f"INSERT INTO {table}_new (user_id, currency, balance) SELECT 1, currency, balance FROM {table}")
                    else:
                        await db.execute(f"INSERT INTO {table}_new (user_id, symbol, amount, average_price_usd, average_price_inr, average_price_eur) SELECT 1, symbol, amount, average_price_usd, average_price_inr, average_price_eur FROM {table}")
                    await db.execute(f"DROP TABLE {table}")
                    await db.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
                    logger.info(f"Migrated {table}")

            try:
                await db.execute(f"ALTER TABLE trades_{mode} ADD COLUMN user_id INTEGER DEFAULT 1")
                await db.execute(f"CREATE INDEX idx_trades_{mode}_user ON trades_{mode}(user_id)")
                logger.info(f"Migrated trades_{mode}")
            except Exception as e:
                pass
                
        # backtest_results
        try:
            await db.execute("ALTER TABLE backtest_results ADD COLUMN user_id INTEGER DEFAULT 1")
        except:
            pass
            
        # strategy_state
        try:
            await db.execute('''
                CREATE TABLE strategy_state_new (
                    user_id INTEGER,
                    symbol TEXT,
                    state_json TEXT,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, symbol)
                )
            ''')
            await db.execute("INSERT INTO strategy_state_new (user_id, symbol, state_json, updated_at) SELECT 1, symbol, state_json, updated_at FROM strategy_state")
            await db.execute("DROP TABLE strategy_state")
            await db.execute("ALTER TABLE strategy_state_new RENAME TO strategy_state")
        except:
            pass
            
        await db.commit()
        logger.info("Database multi-tenant migration complete!")

if __name__ == "__main__":
    asyncio.run(migrate())
