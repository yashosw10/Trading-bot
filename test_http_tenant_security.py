import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from test_security_phase39 import isolated_db, api, auth, database


def test_http_tenants_and_websocket_rejections(isolated_db, monkeypatch):
    import utils
    from exchange import CoinDCXClient

    async def fixed_price(symbol):
        return 100.0

    async def forbid_exchange_order(*args, **kwargs):
        raise AssertionError("Exchange orders are forbidden in this test")

    monkeypatch.setattr(utils, "fetch_current_price", fixed_price)
    monkeypatch.setattr(CoinDCXClient, "place_order", forbid_exchange_order)
    async def seed():
        users = []
        for email, balance in (("tenant-a@example.test", 1000), ("tenant-b@example.test", 2000)):
            uid, _ = await database.create_user(email, "test-hash")
            async with database.get_db_conn() as db:
                await db.execute("UPDATE users SET is_verified=1 WHERE id=?", (uid,))
                await db.commit()
            await database.set_balance("USD", balance, uid)
            assert await database.execute_trade("BTC/USDT", "buy", "USD", balance / 1000, 100, 0, uid)
            users.append(uid)
        unverified, _ = await database.create_user("pending@example.test", "test-hash")
        return *users, unverified

    a, b, pending = asyncio.run(seed())
    def headers(uid):
        return {"Authorization": "Bearer " + auth.create_access_token({"sub": str(uid)})}

    with TestClient(api.app) as client:
        for uid, other, expected in ((a, b, 900), (b, a, 1900)):
            h = headers(uid)
            quantity = 1 if uid == a else 2
            expected = 900 if uid == a else 1800
            assert client.get("/api/balances", headers=h, params={"user_id": other}).json()["USD"] == expected
            assert client.get("/api/positions", headers=h, params={"user_id": other}).json()["BTC/USDT"]["amount"] == quantity
            trades = client.get("/api/trades", headers=h, params={"user_id": other}).json()
            assert len(trades) == 1 and trades[0]["amount"] == quantity
            assert client.put("/api/config", headers=h, json={"user_id": other, "base_order": 123 + uid}).status_code == 200
            assert client.get("/api/config", headers=h).json()["base_order"] == 123 + uid
            assert client.post("/api/orders", headers=h, json={"symbol": "BTC/USDT", "side": "buy", "amount": 0.1, "user_id": other}).status_code == 200
            assert client.get("/api/trades", headers=h).json()[0]["amount"] == 0.1
        assert client.post("/api/add-funds", headers=headers(a), json={"currency": "USD", "amount": 1, "clear_history": True, "user_id": b}).status_code == 200
        assert client.get("/api/trades", headers=headers(a)).json() == []
        assert len(client.get("/api/trades", headers=headers(b)).json()) == 2
        assert client.get("/api/positions", headers=headers(b)).json()["BTC/USDT"]["amount"] == 2.1
        assert client.post("/api/orders", headers=headers(a), json={"symbol": "BTC/USDT", "side": "buy", "amount": 0.2}).status_code == 200
        assert client.post("/api/add-funds", headers=headers(b), json={"currency": "USD", "amount": 1, "clear_history": True, "user_id": a}).status_code == 200
        assert len(client.get("/api/trades", headers=headers(a)).json()) == 1
        assert client.get("/api/trades", headers=headers(b)).json() == []
        for path in ("/api/balances", "/api/positions", "/api/trades", "/api/config", "/api/ws-ticket"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 401
            assert client.get(path, headers=headers(pending)).status_code == 403
        for path, payload in (("/api/orders", {"symbol": "BTC/USDT", "side": "buy", "amount": 1}),
                              ("/api/add-funds", {"currency": "USD", "amount": 1})):
            assert client.post(path, json=payload).status_code == 401
            assert client.post(path, json=payload, headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert client.put("/api/config", json={"base_order": 1}).status_code == 401
        assert client.get("/api/ws-ticket", headers=headers(999999)).status_code == 403
        ticket = client.get("/api/ws-ticket", headers=headers(a)).json()["ticket"]
        api.ws_tickets[ticket] = (a, 0)
        for value in (None, "invalid", "../../bad", ticket):
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect("/ws" + ("?ticket=" + value if value else "")):
                    pass
        revoked = client.get("/api/ws-ticket", headers=headers(b)).json()["ticket"]
        own_ticket = client.get("/api/ws-ticket", headers=headers(a)).json()["ticket"]
        with client.websocket_connect(f"/ws?ticket={own_ticket}&user_id={b}") as socket:
            socket.send_json({"user_id": b, "channel": "private"})
            asyncio.run(api.manager.broadcast_to_user(a, "a-only"))
            assert socket.receive_text() == "a-only"
        async def revoke():
            async with database.get_db_conn() as db:
                await db.execute("UPDATE users SET is_verified=0 WHERE id=?", (b,))
                await db.commit()
        asyncio.run(revoke())
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws?ticket=" + revoked):
                pass
        assert not api.ws_tickets.get(revoked)
        assert not any(api.manager.active_connections.values())
