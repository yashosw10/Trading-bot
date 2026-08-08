with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()

limiter_imports = """
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from fastapi import Request
limiter = Limiter(key_func=get_remote_address)
"""

limiter_attach = """
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
"""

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

# Insert imports at top
code = code.replace("import asyncio", "import asyncio\n" + limiter_imports)

# Insert attach and auth code right after app = FastAPI
target = 'app = FastAPI(title="Trading Bot API", lifespan=lifespan)'
code = code.replace(target, target + "\n" + limiter_attach + "\n" + auth_code)

with open('api.py', 'w', encoding='utf-8') as f:
    f.write(code)
