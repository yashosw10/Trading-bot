with open('api.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Remove the broken auth block
auth_start = -1
for i, line in enumerate(lines):
    if line.startswith('from pydantic import BaseModel'):
        auth_start = i
        break

if auth_start != -1:
    lines = lines[:auth_start] + [lines[-1]]

# Insert auth block properly at line 140 (approx, where app is fully initialized)
insert_target = 'app.state.limiter = limiter\n'
insert_idx = -1
for i, line in enumerate(lines):
    if line == insert_target:
        insert_idx = i + 2
        break

auth_code = """
from pydantic import BaseModel
class AuthRequest(BaseModel):
    email: str
    password: str

@app.post("/api/auth/register")
@limiter.limit("5/minute")
async def register(req: AuthRequest, request: Request):
    from fastapi import HTTPException
    existing = await database.get_user_by_email(req.email)
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    pwd_hash = auth.get_password_hash(req.password)
    user_id = await database.create_user(req.email, pwd_hash)
    token = auth.create_access_token({"sub": str(user_id)})
    return {"status": "success", "token": token, "user_id": user_id}

@app.post("/api/auth/login")
@limiter.limit("10/minute")
async def login(req: AuthRequest, request: Request):
    from fastapi import HTTPException
    user = await database.get_user_by_email(req.email)
    if not user or not auth.verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = auth.create_access_token({"sub": str(user["id"])})
    return {"status": "success", "token": token, "user_id": user["id"]}

@app.get("/api/auth/me")
async def get_me(user_id: int = Depends(auth.get_current_user)):
    return {"user_id": user_id}

"""

if insert_idx != -1:
    lines = lines[:insert_idx] + [auth_code] + lines[insert_idx:]

with open('api.py', 'w', encoding='utf-8') as f:
    f.write(''.join(lines))
