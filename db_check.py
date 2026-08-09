import sqlite3

def check():
    conn = sqlite3.connect('paper_trading.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT id, email, is_verified FROM users")
    users = [dict(r) for r in cur.fetchall()]
    
    yash_user = None
    for u in users:
        if 'yashosw10' in u['email'].lower():
            yash_user = u
            break
            
    if yash_user:
        print("Found User:", yash_user)
        cur.execute("SELECT * FROM bot_config WHERE user_id = ?", (yash_user['id'],))
        config = dict(cur.fetchone() or {})
        print("Config:", config)
    else:
        print("User not found.")
        print("All emails:", [u['email'] for u in users])

if __name__ == '__main__':
    check()
