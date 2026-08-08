import re

with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()

# 1. Imports
imports = """
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from fastapi import Request

limiter = Limiter(key_func=get_remote_address)
"""
code = code.replace("from fastapi import FastAPI, Request", "from fastapi import FastAPI, Request\n" + imports)

# 2. App attach
attach = """
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
"""
code = code.replace("app = FastAPI(title=\"Trading Bot API\")", "app = FastAPI(title=\"Trading Bot API\")\n" + attach)

# 3. Add to /api/auth/register and /api/auth/login
code = code.replace("@app.post(\"/api/auth/register\")\nasync def register(req: AuthRequest):", "@app.post(\"/api/auth/register\")\n@limiter.limit(\"5/minute\")\nasync def register(req: AuthRequest, request: Request):")
code = code.replace("@app.post(\"/api/auth/login\")\nasync def login(req: AuthRequest):", "@app.post(\"/api/auth/login\")\n@limiter.limit(\"10/minute\")\nasync def login(req: AuthRequest, request: Request):")

with open('api.py', 'w', encoding='utf-8') as f:
    f.write(code)
