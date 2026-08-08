import re

with open('api.py', 'r') as f:
    code = f.read()

# 1. Replace ws_tickets logic
old_ws = r'ws_tickets = set\(\).*?return \{"ticket": ticket\}'
new_ws = '''import uuid
ws_tickets = {}

@app.get("/api/ws-ticket")
async def get_ws_ticket(user_id: int = Depends(auth.get_current_user)):
    ticket = str(uuid.uuid4())
    ws_tickets[ticket] = user_id
    
    async def expire_ticket():
        await asyncio.sleep(60)
        ws_tickets.pop(ticket, None)
    
    asyncio.create_task(expire_ticket())
    return {"ticket": ticket}'''
code = re.sub(old_ws, new_ws, code, flags=re.DOTALL)

# 2. Replace ConnectionManager
old_cm = r'class ConnectionManager:.*?def disconnect.*?except Exception:\n                pass'
new_cm = '''class ConnectionManager:
    def __init__(self):
        self.active_connections = {}

    async def connect(self, websocket, user_id):
        await websocket.accept()
        if user_id not in self.active_connections:
            self.active_connections[user_id] = []
        self.active_connections[user_id].append(websocket)

    def disconnect(self, websocket, user_id):
        if user_id in self.active_connections and websocket in self.active_connections[user_id]:
            self.active_connections[user_id].remove(websocket)

    async def broadcast_to_user(self, user_id, message: str):
        if user_id in self.active_connections:
            for connection in self.active_connections[user_id]:
                try:
                    await connection.send_text(message)
                except Exception:
                    pass'''
code = re.sub(old_cm, new_cm, code, flags=re.DOTALL)

# 3. Replace websocket_endpoint
old_we = r'@app\.websocket\("/ws"\)\nasync def websocket_endpoint.*?manager\.disconnect\(websocket\)'
new_we = '''@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    ticket = websocket.query_params.get("ticket")
    user_id = ws_tickets.pop(ticket, None)
    if not user_id:
        await websocket.close(code=1008)
        return
    await manager.connect(websocket, user_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, user_id)'''
code = re.sub(old_we, new_we, code, flags=re.DOTALL)

# 4. Fix health endpoint (hardcode user_id=1 for DB check)
code = re.sub(r'await database\.get_bot_config\(user_id\)', 'await database.get_bot_config(1)', code)

with open('api.py', 'w') as f:
    f.write(code)
