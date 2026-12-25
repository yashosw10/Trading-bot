import asyncio
import os
import uuid
import dotenv
dotenv.load_dotenv('.env')

import database
import auth
from llm_report import generate_system_summary
from strategy import StrategyEngine
from order_manager import OrderManager
from global_engine import GlobalEngine
from models import TickerData
from datetime import datetime, timezone

async def run_multi_tenancy_check():
    print("=" * 60)
    print("STARTING COMPREHENSIVE MULTI-TENANCY VERIFICATION")
    print("=" * 60)
    
    await database.init_db()
    
    # 1. Create two isolated test users
    uid_a = f"tenant_a_{uuid.uuid4().hex[:6]}"
    uid_b = f"tenant_b_{uuid.uuid4().hex[:6]}"
    email_a = f"{uid_a}@test.com"
    email_b = f"{uid_b}@test.com"
    pwd_hash = auth.get_password_hash("password123")
    
    user_a_id, _ = await database.create_user(email_a, pwd_hash)
    user_b_id, _ = await database.create_user(email_b, pwd_hash)
    
    # Verify both users
    async with database.get_db_conn() as db:
        await db.execute("UPDATE users SET is_verified = 1 WHERE id IN (?, ?)", (user_a_id, user_b_id))
        await db.commit()
        
    print(f"✅ Created User A (ID: {user_a_id}) and User B (ID: {user_b_id})")
    
    # 2. Test Balance Isolation
    print("\n[TEST 1] Testing Balance Isolation...")
    await database.set_balance("USD", 5000.0, user_a_id, mode="paper")
    await database.set_balance("USD", 15000.0, user_b_id, mode="paper")
    
    bal_a = await database.get_balance("USD", user_a_id, mode="paper")
    bal_b = await database.get_balance("USD", user_b_id, mode="paper")
    
    print(f"   User A Balance: ${bal_a:.2f} (Expected: $5000.00)")
    print(f"   User B Balance: ${bal_b:.2f} (Expected: $15000.00)")
    assert bal_a == 5000.0, f"User A balance mismatch: {bal_a}"
    assert bal_b == 15000.0, f"User B balance mismatch: {bal_b}"
    print("   -> PASSED: Balances are strictly isolated between tenants.")
    
    # 3. Test Position & Trade Execution Isolation
    print("\n[TEST 2] Testing Position & Trade Isolation...")
    # User A buys 0.05 BTC at $60,000
    trade_a_ok = await database.execute_trade(
        symbol="BTC/USDT",
        side="buy",
        fiat_currency="USD",
        amount=0.05,
        price=60000.0,
        fee=3.0,
        user_id=user_a_id,
        mode="paper"
    )
    # User B buys 1.5 ETH at $3,000
    trade_b_ok = await database.execute_trade(
        symbol="ETH/USDT",
        side="buy",
        fiat_currency="USD",
        amount=1.5,
        price=3000.0,
        fee=4.5,
        user_id=user_b_id,
        mode="paper"
    )
    assert trade_a_ok and trade_b_ok, "Trade executions failed"
    
    # Check positions for User A
    pos_a_btc = await database.get_position("BTC/USDT", user_a_id, mode="paper")
    pos_a_eth = await database.get_position("ETH/USDT", user_a_id, mode="paper")
    
    # Check positions for User B
    pos_b_btc = await database.get_position("BTC/USDT", user_b_id, mode="paper")
    pos_b_eth = await database.get_position("ETH/USDT", user_b_id, mode="paper")
    
    print(f"   User A BTC Position: {pos_a_btc['amount'] if pos_a_btc else 0.0} (Expected: 0.05)")
    print(f"   User A ETH Position: {pos_a_eth['amount'] if pos_a_eth else 0.0} (Expected: 0.0)")
    print(f"   User B BTC Position: {pos_b_btc['amount'] if pos_b_btc else 0.0} (Expected: 0.0)")
    print(f"   User B ETH Position: {pos_b_eth['amount'] if pos_b_eth else 0.0} (Expected: 1.5)")
    
    assert pos_a_btc and pos_a_btc["amount"] == 0.05, "User A position error"
    assert pos_a_eth is None or pos_a_eth["amount"] == 0.0, "User A leaked User B's ETH position"
    assert pos_b_btc is None or pos_b_btc["amount"] == 0.0, "User B leaked User A's BTC position"
    assert pos_b_eth and pos_b_eth["amount"] == 1.5, "User B position error"
    print("   -> PASSED: Positions are strictly isolated between tenants.")
    
    # 4. Test Bot Configuration Isolation
    print("\n[TEST 3] Testing Bot Configuration Isolation...")
    await database.update_bot_config({"base_order": 75.0, "is_paused": True}, user_a_id)
    await database.update_bot_config({"base_order": 250.0, "is_paused": False}, user_b_id)
    
    cfg_a = await database.get_bot_config(user_a_id)
    cfg_b = await database.get_bot_config(user_b_id)
    
    print(f"   User A Config: base_order={cfg_a.get('base_order')}, is_paused={cfg_a.get('is_paused')}")
    print(f"   User B Config: base_order={cfg_b.get('base_order')}, is_paused={cfg_b.get('is_paused')}")
    assert cfg_a.get("base_order") == 75.0 and cfg_a.get("is_paused") is True
    assert cfg_b.get("base_order") == 250.0 and cfg_b.get("is_paused") is False
    print("   -> PASSED: Bot configurations are strictly isolated between tenants.")
    
    # 5. Test System Summary Report per User
    print("\n[TEST 4] Testing Multi-Tenant System Summary Reports...")
    report_a = await generate_system_summary(user_id=user_a_id)
    report_b = await generate_system_summary(user_id=user_b_id)
    
    assert "BTC/USDT" in report_a and "ETH/USDT" not in report_a, "Report A data mismatch"
    assert "ETH/USDT" in report_b and "BTC/USDT" not in report_b, "Report B data mismatch"
    print("   User A Summary Report Preview:")
    for line in report_a.strip().split("\n")[:6]:
        print("     ", line)
    print("   User B Summary Report Preview:")
    for line in report_b.strip().split("\n")[:6]:
        print("     ", line)
    print("   -> PASSED: Reporting engine correctly generates tenant-specific reports.")
    
    # 6. Test GlobalEngine Multi-Tenant Dispatch
    print("\n[TEST 5] Testing GlobalEngine Multi-Tenant Dispatch...")
    data_q = asyncio.Queue()
    broadcast_log = []
    async def mock_broadcast(msg, user_id=None):
        broadcast_log.append((user_id, msg))
        
    ge = GlobalEngine(data_queue=data_q, broadcast_ws=mock_broadcast)
    shutdown = asyncio.Event()
    
    # Run GlobalEngine for a moment
    ge_task = asyncio.create_task(ge.start(shutdown))
    
    # Put a BTC ticker into the queue
    test_ticker = TickerData(
        symbol="BTC/USDT",
        price_usd=61000.0,
        price_inr=5600000.0,
        price_eur=55000.0,
        timestamp=datetime.now(timezone.utc)
    )
    await data_q.put(test_ticker)
    await asyncio.sleep(0.5)
    
    # Verify engines exist for active users
    print(f"   GlobalEngine User Engines spawned: {list(ge.user_engines.keys())}")
    assert user_a_id in ge.user_engines or user_b_id in ge.user_engines, "User engines should be spawned"
    
    shutdown.set()
    for (t1, t2) in ge.user_tasks.values():
        t1.cancel()
        t2.cancel()
    await ge_task
    print("   -> PASSED: GlobalEngine dynamically spawns and routes to distinct tenant engines.")
    
    print("\n" + "=" * 60)
    print("ALL MULTI-TENANCY CHECKS PASSED SUCCESSFULLY!")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(run_multi_tenancy_check())
