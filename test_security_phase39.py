import asyncio
import hashlib
import os
from datetime import datetime, timedelta

import pytest
from cryptography.fernet import Fernet

os.environ["JWT_SECRET"] = "pytest-only-jwt-key-for-isolated-tests-32-bytes"
os.environ["MASTER_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

import api
import auth
import database
from fastapi.testclient import TestClient


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    import utils
    async def no_network(*args, **kwargs):
        return None
    async def idle_streamer(self, shutdown_event):
        await shutdown_event.wait()
    monkeypatch.setattr(utils, "update_fx_rates", no_network)
    monkeypatch.setattr(api.Streamer, "start", idle_streamer)
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "isolated.sqlite3"))
    monkeypatch.setattr(database, "_db_conn", None)
    asyncio.run(database.init_db())
    yield
    if database._db_conn is not None:
        asyncio.run(database._db_conn.close())
        database._db_conn = None


@pytest.mark.asyncio
async def test_otp_consumed_once_and_wrong_user_rejected(isolated_db):
    user_a, otp = await database.create_user("a@example.test", "hash-a")
    user_b, _ = await database.create_user("b@example.test", "hash-b")
    assert len(otp) == 6 and otp.isdigit() and int(otp) >= 100000
    assert not (await database.verify_user("b@example.test", otp))[0]
    assert (await database.verify_user("a@example.test", otp))[0]
    assert not (await database.verify_user("a@example.test", otp))[0]


@pytest.mark.asyncio
async def test_connection_rolls_back_on_cancellation(isolated_db):
    async def interrupted_write():
        async with database.get_db_conn() as db:
            await db.execute("INSERT INTO wallet_paper VALUES (?, ?, ?)", (123, "USD", 10))
            raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await interrupted_write()
    assert await asyncio.wait_for(database.get_balance("USD", 123), timeout=5) == 0
    async with database.get_db_conn() as db:
        assert not db.in_transaction


@pytest.mark.asyncio
async def test_otp_expiry_attempt_limit_resend_and_parallel_consumption(isolated_db):
    _, otp = await database.create_user("otp@example.test", "hash")
    for _ in range(5):
        assert not (await database.verify_user("otp@example.test", "000000"))[0]
    assert not (await database.verify_user("otp@example.test", otp))[0]
    resent = await database.resend_otp("otp@example.test")
    assert not (await database.verify_user("otp@example.test", otp))[0]
    for _round in range(10):
        email = f"concurrent-{_round}@example.test"
        await database.create_user(email, "hash")
        resend_email = f"resend-{_round}@example.test"
        await database.create_user(resend_email, "hash")
        concurrent_code = await database.resend_otp(email)
        results = await asyncio.wait_for(asyncio.gather(
            database.verify_user(email, concurrent_code),
            database.verify_user(email, concurrent_code),
            database.resend_otp(resend_email),
            *(database.get_balance("USD", 999, "paper") for _ in range(8)),
            *(database.add_balance("USD", 1, 999, "paper") for _ in range(8)),
            *(database.upsert_strategy_state("BTC/USDT", "{}", 999) for _ in range(4)),
        ), timeout=5)
        assert sum(isinstance(x, tuple) and x[0] for x in results) == 1
        assert await database.get_balance("USD", 999, "paper") == pytest.approx(8 * (_round + 1))
    _, expired = await database.create_user("expired@example.test", "hash")
    async with database.get_db_conn() as db:
        await db.execute("UPDATE users SET otp_expires_at=? WHERE email=?", ((datetime.utcnow()-timedelta(minutes=1)).isoformat(), "expired@example.test"))
        await db.commit()
    assert not (await database.verify_user("expired@example.test", expired))[0]


def test_ws_ticket_routes_and_tenant_delivery(isolated_db, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    async def setup():
        a, _ = await database.create_user("wa@example.test", "h")
        b, _ = await database.create_user("wb@example.test", "h")
        async with database.get_db_conn() as db:
            await db.execute("UPDATE users SET is_verified=1 WHERE id IN (?,?)", (a,b)); await db.commit()
        return a,b
    a,b=asyncio.run(setup())
    token_a=auth.create_access_token({"sub":str(a)}); token_b=auth.create_access_token({"sub":str(b)})
    with TestClient(api.app) as client:
        ta=client.get('/api/ws-ticket',headers={'Authorization':f'Bearer {token_a}'}).json()['ticket']
        tb=client.get('/api/ws-ticket',headers={'Authorization':f'Bearer {token_b}'}).json()['ticket']
        with client.websocket_connect('/ws?ticket='+ta) as wa, client.websocket_connect('/ws?ticket='+tb) as wb:
            asyncio.run(api.manager.broadcast_to_user(a, 'private-a'))
            assert wa.receive_text() == 'private-a'
            asyncio.run(api.manager.broadcast_to_user(b, 'private-b'))
            assert wb.receive_text() == 'private-b'
            assert a != b
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/ws?ticket='+ta): pass
        assert a not in api.manager.active_connections or not api.manager.active_connections[a]

