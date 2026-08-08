with open('database.py', 'a', encoding='utf-8') as f:
    f.write('''

async def get_all_active_symbols() -> list:
    async with get_db_conn() as db:
        async with db.execute("SELECT symbols FROM bot_config WHERE is_paused = 0") as cursor:
            rows = await cursor.fetchall()
            all_symbols = set()
            for row in rows:
                syms = row[0]
                if syms:
                    for s in syms.split(","):
                        if s.strip():
                            all_symbols.add(s.strip())
            if not all_symbols:
                return ["BTC/USDT", "ETH/USDT"]
            return list(all_symbols)
''')
