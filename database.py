import aiosqlite
import asyncio
from loguru import logger
import contextlib
import os
from cryptography.fernet import Fernet
from config import required_secret

def get_cipher():
    key = required_secret("MASTER_ENCRYPTION_KEY")
    return Fernet(key.encode() if isinstance(key, str) else key)

def encrypt_api_key(value: str) -> str:
    if not value: return ""
    return get_cipher().encrypt(value.encode()).decode()

def decrypt_api_key(token: str) -> str:
    if not token: return ""
    return get_cipher().decrypt(token.encode()).decode()

DB_FILE = 'paper_trading.db'

_db_conn = None
_db_lock = asyncio.Lock()

@contextlib.asynccontextmanager
async def get_db_conn():
    global _db_conn
    async with _db_lock:
        if _db_conn is None:
            _db_conn = await aiosqlite.connect(DB_FILE)
            _db_conn.row_factory = aiosqlite.Row
            await _db_conn.execute("PRAGMA journal_mode=WAL;")
            await _db_conn.execute("PRAGMA busy_timeout=5000;")
        try:
            yield _db_conn
        except BaseException:
            if _db_conn.in_transaction:
                await _db_conn.rollback()
            raise


def _safe_mode(mode: str) -> str:
    if mode not in ['paper', 'live']:
        raise ValueError(f"Invalid mode: {mode}")
    return mode

async def init_db():
    get_cipher()  # Fail fast on boot if MASTER_ENCRYPTION_KEY is missing
    async with get_db_conn() as db:
        await db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                is_verified BOOLEAN DEFAULT 0,
                otp_hash TEXT,
                otp_expires_at DATETIME,
                otp_attempts INTEGER DEFAULT 0
            )
        ''')

        for mode in ['paper', 'live']:
            await db.execute(f'''
                CREATE TABLE IF NOT EXISTS wallet_{_safe_mode(mode)} (
                    user_id INTEGER,
                    currency TEXT,
                    balance REAL,
                    PRIMARY KEY (user_id, currency)
                )
            ''')
            
            await db.execute(f'''
                CREATE TABLE IF NOT EXISTS positions_{_safe_mode(mode)} (
                    user_id INTEGER,
                    symbol TEXT,
                    amount REAL,
                    average_price_usd REAL,
                    average_price_inr REAL,
                    average_price_eur REAL,
                    PRIMARY KEY (user_id, symbol)
                )
            ''')
            
            await db.execute(f'''
                CREATE TABLE IF NOT EXISTS trades_{_safe_mode(mode)} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    symbol TEXT,
                    side TEXT,
                    fiat_currency TEXT,
                    amount REAL,
                    price REAL,
                    fee REAL,
                    pnl_fiat REAL DEFAULT 0.0,
                    pnl_percent REAL DEFAULT 0.0,
                    mfe REAL DEFAULT 0.0,
                    mae REAL DEFAULT 0.0,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            await db.execute(f"CREATE INDEX IF NOT EXISTS idx_trades_{_safe_mode(mode)}_user ON trades_{_safe_mode(mode)}(user_id)")
            
        await db.execute('''
            CREATE TABLE IF NOT EXISTS bot_config (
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
                coindcx_api_key_enc TEXT DEFAULT '',
                coindcx_api_secret_enc TEXT DEFAULT '',
                updated_at TEXT DEFAULT (datetime('now'))
            )
        ''')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS fx_rates (
                currency TEXT PRIMARY KEY,
                rate REAL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Seed with initial rates if empty
        await db.execute('INSERT OR IGNORE INTO fx_rates (currency, rate) VALUES ("INR", 83.0)')
        await db.execute('INSERT OR IGNORE INTO fx_rates (currency, rate) VALUES ("EUR", 0.92)')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS backtest_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                strategy TEXT,
                start_date TEXT,
                end_date TEXT,
                initial_balance REAL,
                final_balance REAL,
                total_return_pct REAL,
                max_drawdown_pct REAL,
                win_rate REAL,
                profit_factor REAL DEFAULT 0.0,
                total_trades INTEGER DEFAULT 0,
                avg_trade_duration_hours REAL DEFAULT 0.0,
                is_mock BOOLEAN DEFAULT 0
            )
        ''')
        
        await db.execute('''
            CREATE TABLE IF NOT EXISTS strategy_state (
                user_id INTEGER,
                symbol TEXT,
                state_json TEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, symbol)
            )
        ''')
        
        await db.commit()
    logger.info("Database initialized for multi-tenant schema.")


# --- User Management ---
async def create_user(email: str, password_hash: str) -> tuple[int, str]:
    import secrets
    import hashlib
    import datetime
    otp = f"{secrets.randbelow(900000) + 100000:06d}"
    otp_hash = hashlib.sha256(otp.encode()).hexdigest()
    expires_at = (datetime.datetime.utcnow() + datetime.timedelta(minutes=10)).isoformat()
    
    async with get_db_conn() as db:
        cursor = await db.execute(
            "INSERT INTO users (email, password_hash, otp_hash, otp_expires_at, otp_attempts) VALUES (?, ?, ?, ?, ?)", 
            (email, password_hash, otp_hash, expires_at, 0)
        )
        user_id = cursor.lastrowid
        # Initialize default config and wallets
        await db.execute('INSERT INTO bot_config (user_id) VALUES (?)', (user_id,))
        for mode in ['paper', 'live']:
            for cur in ['USD', 'INR', 'EUR']:
                await db.execute(f'INSERT INTO wallet_{mode} (user_id, currency, balance) VALUES (?, ?, 0.0)', (user_id, cur))
        await db.commit()
        return user_id, otp

async def verify_user(email: str, otp: str) -> tuple[bool, str]:
    import hashlib
    import hmac
    import datetime
    async with get_db_conn() as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute("SELECT id, otp_hash, otp_expires_at, otp_attempts FROM users WHERE email = ? AND is_verified = 0", (email,)) as cursor:
            row = await cursor.fetchone()
            if not row:
                await db.rollback()
                return False, "User not found or already verified"
            
            if row['otp_attempts'] >= 5:
                await db.rollback()
                return False, "Too many failed attempts. Please request a new OTP."
                
            expires_at_str = row['otp_expires_at']
            if expires_at_str:
                expires_at = datetime.datetime.fromisoformat(expires_at_str)
                if datetime.datetime.utcnow() > expires_at:
                    await db.rollback()
                    return False, "OTP has expired. Please request a new one."
            
            provided_hash = hashlib.sha256(otp.encode()).hexdigest()
            if not hmac.compare_digest(provided_hash, row['otp_hash'] or ""):
                await db.execute("UPDATE users SET otp_attempts = otp_attempts + 1 WHERE id = ?", (row['id'],))
                await db.commit()
                return False, "Invalid OTP"
            
            await db.execute("UPDATE users SET is_verified = 1, otp_hash = NULL, otp_expires_at = NULL, otp_attempts = 0 WHERE id = ?", (row['id'],))
            await db.commit()
            return True, "Verified successfully"

async def resend_otp(email: str) -> str:
    import secrets
    import hashlib
    import datetime
    otp = f"{secrets.randbelow(900000) + 100000:06d}"
    otp_hash = hashlib.sha256(otp.encode()).hexdigest()
    expires_at = (datetime.datetime.utcnow() + datetime.timedelta(minutes=10)).isoformat()
    
    async with get_db_conn() as db:
        await db.execute(
            "UPDATE users SET otp_hash = ?, otp_expires_at = ?, otp_attempts = 0 WHERE email = ? AND is_verified = 0",
            (otp_hash, expires_at, email)
        )
        await db.commit()
        return otp

async def get_user_by_email(email: str) -> dict:
    async with get_db_conn() as db:
        async with db.execute("SELECT * FROM users WHERE email = ?", (email,)) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

async def is_verified_user(user_id: int) -> bool:
    async with get_db_conn() as db:
        async with db.execute("SELECT is_verified FROM users WHERE id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return bool(row and row[0])

async def get_active_users() -> list[int]:
    """Returns all user_ids that have a bot configuration"""
    async with get_db_conn() as db:
        async with db.execute("SELECT user_id FROM bot_config") as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

# --- Core Trading Functions ---
async def insert_backtest_result(result: dict, user_id: int) -> bool:
    async with get_db_conn() as db:
        try:
            await db.execute('''
                INSERT INTO backtest_results (
                    user_id, strategy, start_date, end_date, initial_balance, final_balance,
                    total_return_pct, max_drawdown_pct, win_rate, profit_factor,
                    total_trades, avg_trade_duration_hours, is_mock
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                user_id,
                result.get('strategy', 'Unknown'),
                result.get('start_date', ''),
                result.get('end_date', ''),
                result.get('initial_balance', 0.0),
                result.get('final_balance', 0.0),
                result.get('total_return_pct', 0.0),
                result.get('max_drawdown_pct', 0.0),
                result.get('win_rate', 0.0),
                result.get('profit_factor', 0.0),
                result.get('total_trades', 0),
                result.get('avg_trade_duration_hours', 0.0),
                int(result.get('is_mock', False))
            ))
            await db.commit()
            return True
        except Exception as e:
            logger.error(f"Failed to insert backtest result: {e}")
            return False

async def get_balance(currency: str, user_id: int, mode: str = 'paper') -> float:
    async with get_db_conn() as db:
        async with db.execute(f'SELECT balance FROM wallet_{_safe_mode(mode)} WHERE user_id = ? AND currency = ?', (user_id, currency)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0.0

async def set_balance(currency: str, amount: float, user_id: int, mode: str = 'paper'):
    async with get_db_conn() as db:
        await db.execute(f'INSERT OR REPLACE INTO wallet_{_safe_mode(mode)} (user_id, currency, balance) VALUES (?, ?, ?)', (user_id, currency, amount))
        await db.commit()

async def add_balance(currency: str, amount: float, user_id: int, mode: str = 'paper'):
    async with get_db_conn() as db:
        await db.execute(f'''
            INSERT INTO wallet_{_safe_mode(mode)} (user_id, currency, balance) VALUES (?, ?, ?)
            ON CONFLICT(user_id, currency) DO UPDATE SET balance = MAX(0, balance + excluded.balance)
        ''', (user_id, currency, amount))
        await db.commit()

async def get_total_profit(fiat_currency: str, user_id: int, mode: str = 'paper') -> float:
    async with get_db_conn() as db:
        async with db.execute(f'SELECT SUM(pnl_fiat) FROM trades_{_safe_mode(mode)} WHERE user_id = ? AND fiat_currency = ?', (user_id, fiat_currency)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row and row[0] else 0.0

async def get_24h_pnl(fiat_currency: str, user_id: int, mode: str = 'paper') -> float:
    async with get_db_conn() as db:
        async with db.execute(f"SELECT SUM(pnl_fiat) FROM trades_{_safe_mode(mode)} WHERE user_id = ? AND fiat_currency = ? AND timestamp >= datetime('now', '-1 day')", (user_id, fiat_currency)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row and row[0] else 0.0

async def get_session_pnl(fiat_currency: str, start_ts: float, user_id: int, mode: str = 'paper') -> float:
    async with get_db_conn() as db:
        async with db.execute(f"SELECT SUM(pnl_fiat) FROM trades_{_safe_mode(mode)} WHERE user_id = ? AND fiat_currency = ? AND timestamp >= datetime(?, 'unixepoch')", (user_id, fiat_currency, start_ts)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row and row[0] else 0.0

async def clear_history(user_id: int, mode: str = 'paper'):
    async with get_db_conn() as db:
        await db.execute(f'DELETE FROM trades_{_safe_mode(mode)} WHERE user_id = ?', (user_id,))
        await db.execute(f'DELETE FROM positions_{_safe_mode(mode)} WHERE user_id = ?', (user_id,))
        await db.commit()

async def get_position(symbol: str, user_id: int, mode: str = 'paper') -> dict:
    async with get_db_conn() as db:
        async with db.execute(f'SELECT amount, average_price_usd, average_price_inr, average_price_eur FROM positions_{_safe_mode(mode)} WHERE user_id = ? AND symbol = ?', (user_id, symbol)) as cursor:
            row = await cursor.fetchone()
            if row:
                return {
                    "amount": row[0],
                    "average_price_usd": row[1],
                    "average_price_inr": row[2],
                    "average_price_eur": row[3]
                }
            return None

async def get_all_positions(user_id: int, mode: str = 'paper') -> list[dict]:
    async with get_db_conn() as db:
        async with db.execute(f'SELECT symbol, amount, average_price_usd, average_price_inr, average_price_eur FROM positions_{_safe_mode(mode)} WHERE user_id = ? AND amount > 0', (user_id,)) as cursor:
            rows = await cursor.fetchall()
            return [{
                "symbol": row[0],
                "amount": row[1],
                "average_price_usd": row[2],
                "average_price_inr": row[3],
                "average_price_eur": row[4]
            } for row in rows]

async def execute_trade(symbol: str, side: str, fiat_currency: str, amount: float, price: float, fee: float, user_id: int, pnl_fiat: float = 0.0, pnl_percent: float = 0.0, mfe: float = 0.0, mae: float = 0.0, mode: str = 'paper'):
    total_cost = (amount * price) + fee if side == 'buy' else (amount * price) - fee
    usd_to_inr = await get_fx_rate("INR")
    usd_to_eur = await get_fx_rate("EUR")
    
    async with get_db_conn() as db:
        async with db.execute("BEGIN IMMEDIATE"):
            if mode == 'paper':
                if side == 'buy':
                    async with db.execute(f'SELECT balance FROM wallet_{_safe_mode(mode)} WHERE user_id = ? AND currency = ?', (user_id, fiat_currency)) as cursor:
                        row = await cursor.fetchone()
                        balance = row[0] if row else 0.0
                    if balance < total_cost:
                        logger.warning(f"Insufficient {fiat_currency} balance for {side} {amount} {symbol} user {user_id}")
                        await db.rollback()
                        return False
            
            if side == 'sell':
                async with db.execute(f'SELECT amount FROM positions_{_safe_mode(mode)} WHERE user_id = ? AND symbol = ?', (user_id, symbol)) as cursor:
                    row = await cursor.fetchone()
                    pos_amount = row[0] if row else 0.0
                if (amount - pos_amount) > 1e-6:
                    logger.warning(f"Insufficient {symbol} amount for {side}: requested {amount}, held {pos_amount} user {user_id}")
                    await db.rollback()
                    return False
                elif pos_amount > 0 and abs(amount - pos_amount) <= 1e-6:
                    amount = pos_amount

            if mode == 'paper':
                if side == 'buy':
                    await db.execute(f'UPDATE wallet_{_safe_mode(mode)} SET balance = balance - ? WHERE user_id = ? AND currency = ?', (total_cost, user_id, fiat_currency))
                else:
                    await db.execute(f'UPDATE wallet_{_safe_mode(mode)} SET balance = balance + ? WHERE user_id = ? AND currency = ?', (total_cost, user_id, fiat_currency))

            async with db.execute(f'SELECT amount, average_price_usd, average_price_inr, average_price_eur FROM positions_{_safe_mode(mode)} WHERE user_id = ? AND symbol = ?', (user_id, symbol)) as cursor:
                pos = await cursor.fetchone()

            new_amount = 0.0
            avg_usd, avg_inr, avg_eur = 0.0, 0.0, 0.0
            
            price_usd = price
            if fiat_currency == 'INR':
                price_usd = price / usd_to_inr
            elif fiat_currency == 'EUR':
                price_usd = price / usd_to_eur

            if pos:
                current_amount, pos_avg_usd = pos[0], pos[1]
                
                if side == 'buy':
                    new_amount = current_amount + amount
                    avg_usd = ((current_amount * pos_avg_usd) + (amount * price_usd)) / new_amount
                    avg_inr = avg_usd * usd_to_inr
                    avg_eur = avg_usd * usd_to_eur
                else:
                    new_amount = current_amount - amount
                    if new_amount <= 0.000001:  
                        new_amount, avg_usd, avg_inr, avg_eur = 0.0, 0.0, 0.0, 0.0
                    else:
                        avg_usd, avg_inr, avg_eur = pos[1], pos[2], pos[3]
                
                await db.execute(f'''
                    UPDATE positions_{_safe_mode(mode)} 
                    SET amount = ?, average_price_usd = ?, average_price_inr = ?, average_price_eur = ? 
                    WHERE user_id = ? AND symbol = ?
                ''', (new_amount, avg_usd, avg_inr, avg_eur, user_id, symbol))
            else:
                if side == 'buy':
                    new_amount = amount
                    avg_usd = price_usd
                    avg_inr = avg_usd * usd_to_inr
                    avg_eur = avg_usd * usd_to_eur
                    await db.execute(f'''
                        INSERT INTO positions_{_safe_mode(mode)} (user_id, symbol, amount, average_price_usd, average_price_inr, average_price_eur)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (user_id, symbol, new_amount, avg_usd, avg_inr, avg_eur))

            await db.execute(f'''
                INSERT INTO trades_{_safe_mode(mode)} (user_id, symbol, side, fiat_currency, amount, price, fee, pnl_fiat, pnl_percent, mfe, mae)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (user_id, symbol, side, fiat_currency, amount, price, fee, pnl_fiat, pnl_percent, mfe, mae))
            
            await db.commit()
            return True

async def get_bot_config(user_id: int = 1) -> dict:
    async with get_db_conn() as db:
        async with db.execute('SELECT * FROM bot_config WHERE user_id = ?', (user_id,)) as cursor:
            row = await cursor.fetchone()
            if row:
                cols = [description[0] for description in cursor.description]
                config = dict(zip(cols, row))
                config["is_paused"] = bool(config.get("is_paused", 0))
                config["trade_alerts_enabled"] = bool(config.get("trade_alerts_enabled", 1))
                config["daily_summary_enabled"] = bool(config.get("daily_summary_enabled", 0))
                config["auto_tune_enabled"] = bool(config.get("auto_tune_enabled", 0))
                sym = config.get("symbols", "")
                config["symbols"] = sym.split(",") if sym else ["BTC/USDT", "ETH/USDT", "BNB/USDT", "SOL/USDT", "XRP/USDT"]
                
                enc_key = config.pop("coindcx_api_key_enc", "")
                enc_secret = config.pop("coindcx_api_secret_enc", "")
                config["coindcx_api_key"] = decrypt_api_key(enc_key) if enc_key else ""
                config["coindcx_api_secret"] = decrypt_api_key(enc_secret) if enc_secret else ""
                
                return config
            return {}

async def update_bot_config(config: dict, user_id: int) -> bool:
    async with get_db_conn() as db:
        set_clauses = []
        values = []
        allowed_keys = [
            'daily_loss_limit', 'max_drawdown_pct', 'max_position_size', 'max_open_positions', 'mode', 
            'is_paused', 'telegram_bot_token', 'telegram_chat_id', 'trade_alerts_enabled', 'daily_summary_enabled', 
            'symbols', 'fee_rate', 'slippage_rate',
            'base_order', 'volume_multiplier', 'max_dca_layers', 'per_trade_stop_pct',
            'rsi_entry_gate', 'grid_tight', 'grid_wide', 'tp_tranche_1_pct', 'tp_tranche_2_pct',
            'auto_tune_enabled', 'llm_api_key', 'coindcx_api_key', 'coindcx_api_secret'
        ]
        for k, v in config.items():
            if k in allowed_keys:
                if k == 'mode' and v not in ('paper', 'live'):
                    logger.warning(f"Invalid mode '{v}' requested, ignoring.")
                    continue
                
                if k == 'coindcx_api_key':
                    set_clauses.append("coindcx_api_key_enc = ?")
                    values.append(encrypt_api_key(v))
                elif k == 'coindcx_api_secret':
                    # Only update if the user actually sent a new secret, avoid overwriting with empty
                    if v and v.strip() != "":
                        set_clauses.append("coindcx_api_secret_enc = ?")
                        values.append(encrypt_api_key(v))
                else:
                    set_clauses.append(f"{k} = ?")
                    if k == 'symbols' and isinstance(v, list):
                        values.append(",".join(v))
                    else:
                        values.append(v)
        if not set_clauses:
            return False
        
        set_clauses.append("updated_at = datetime('now')")
        query = f"UPDATE bot_config SET {', '.join(set_clauses)} WHERE user_id = ?"
        values.append(user_id)
        await db.execute(query, tuple(values))
        await db.commit()
        return True

async def upsert_strategy_state(symbol: str, state_json: str, user_id: int):
    async with get_db_conn() as db:
        await db.execute('''
            INSERT INTO strategy_state (user_id, symbol, state_json, updated_at) 
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(user_id, symbol) DO UPDATE SET 
                state_json = excluded.state_json,
                updated_at = excluded.updated_at
        ''', (user_id, symbol, state_json))
        await db.commit()

async def get_all_strategy_states(user_id: int) -> dict[str, str]:
    states = {}
    async with get_db_conn() as db:
        async with db.execute('SELECT symbol, state_json FROM strategy_state WHERE user_id = ?', (user_id,)) as cur:
            async for row in cur:
                states[row['symbol']] = row['state_json']
    return states

async def get_fx_rate(currency: str) -> float:
    if currency == 'USD':
        return 1.0
    async with get_db_conn() as db:
        async with db.execute('SELECT rate FROM fx_rates WHERE currency = ?', (currency,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else (83.0 if currency == 'INR' else 0.92)

async def update_fx_rate(currency: str, rate: float):
    async with get_db_conn() as db:
        await db.execute('''
            INSERT INTO fx_rates (currency, rate, updated_at) 
            VALUES (?, ?, datetime('now'))
            ON CONFLICT(currency) DO UPDATE SET rate = excluded.rate, updated_at = datetime('now')
        ''', (currency, rate))
        await db.commit()


async def get_all_active_symbols() -> list:
    async with get_db_conn() as db:
        async with db.execute("SELECT symbols FROM bot_config") as cursor:
            rows = await cursor.fetchall()
            all_symbols = set()
            for row in rows:
                syms = row[0]
                if syms:
                    for s in syms.split(","):
                        clean_s = s.strip().upper()
                        if clean_s:
                            clean_s = clean_s if "/" in clean_s else f"{clean_s}/USDT"
                            all_symbols.add(clean_s)

            if not all_symbols:
                return ["BTC/USDT", "ETH/USDT"]
            return list(all_symbols)


async def get_all_users():
    import aiosqlite
    async with aiosqlite.connect(DB_FILE) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users") as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
