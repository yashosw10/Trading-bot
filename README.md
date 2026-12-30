# TradingBot Dashboard

A multi-tenant cryptocurrency trading dashboard with a FastAPI backend, a Next.js interface, and CoinDCX integration. Explore portfolios, configure strategies, inspect trades, and run backtests from one workspace.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Storage-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

**Explore** [Features](#features) · [Architecture](#architecture) · [Quick start](#quick-start) · [Configuration](#configuration) · [API explorer](#api-explorer) · [Testing](#testing) · [Deployment](#deployment)

## Features

| Area | What you can explore |
| --- | --- |
| Portfolio | Balances, positions, profit, and trade history |
| Trading | Paper orders, strategy controls, risk settings, and optional CoinDCX live mode |
| Market data | Price charts, indicators, order book updates, and market regimes |
| Research | Backtests, performance reports, and optional AI suggestions |
| Accounts | Registration, email verification, JWT authentication, and per-user settings |

## Architecture

```mermaid
flowchart LR
    Browser[Browser] --> Next[Next.js dashboard]
    Next -->|HTTP proxy| API[FastAPI]
    Browser <-->|WebSocket with ticket| API
    API --> DB[(SQLite)]
    API --> Engine[Per-user strategy engines]
    Engine --> Orders[Per-user order managers]
    Orders --> DB
    Orders -->|Live mode only| CoinDCX[CoinDCX]
    Feed[Market streamer] --> Engine
    CoinDCX --> Feed
    Feed -->|Public updates| API
    Orders -->|Private updates| API
```

<details>
<summary>Browse the project structure</summary>

| File or directory | Role |
| --- | --- |
| `api.py` | FastAPI routes, WebSockets, and application lifespan |
| `auth.py`, `config.py` | JWT authentication and environment loading |
| `database.py` | SQLite schema, portfolio records, and user settings |
| `strategy.py`, `global_engine.py` | Strategy logic and per-user engine coordination |
| `order_manager.py`, `exchange.py` | Order processing and CoinDCX integration |
| `streamer.py` | Market data collection and publishing |
| `backtest.py`, `event_backtester.py` | Backtesting workflows |
| `quant_bridge.py`, `quant_engine_cpp/` | Optional native quant engine and Python fallback |
| `frontend/` | Next.js dashboard and API proxy |
| `docker-compose.yml`, `nginx.conf` | Container services and reverse proxy |

</details>

## Quick start

Use Python 3.10 or later and Node.js 20 or later. Run the backend and frontend in separate terminals.

<details open>
<summary>1. Set up the backend</summary>

From the repository root in PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install --pre pandas-ta
Copy-Item .env.example .env
```

On macOS or Linux, activate with `source venv/bin/activate` and copy with `cp .env.example .env`.

Edit `.env` before starting. Set a unique `JWT_SECRET` and a valid Fernet `MASTER_ENCRYPTION_KEY`. Generate them locally using a password manager and `cryptography.fernet.Fernet.generate_key()` respectively. Keep the encryption key stable across restarts so saved credentials remain decryptable.

```powershell
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

The backend initializes `paper_trading.db` in the working directory. Use a fresh checkout or a separate working directory with an appropriate configuration for experiments. Back up existing data before starting.

</details>

<details open>
<summary>2. Start the dashboard</summary>

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open [the dashboard](http://localhost:3000) and [the API documentation](http://localhost:8000/docs). Email verification requires working SMTP settings.

</details>

<details>
<summary>3. Explore safely</summary>

1. Register and verify your email using the configured mail service.
2. Sign in and review the account settings.
3. Keep the account in **paper** mode while exploring funds, positions, and orders.
4. Review strategy settings and backtest results before considering any live integration.

Live mode can submit real orders. Configure exchange credentials only when you intend to use it and understand the risks.

</details>

## Configuration

Copy `.env.example` to `.env` and fill in the values locally. Never commit `.env` or real credentials.

| Variable | Purpose |
| --- | --- |
| `JWT_SECRET` | Required signing secret for access tokens |
| `MASTER_ENCRYPTION_KEY` | Required Fernet key for stored exchange credentials |
| `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS` | Email verification delivery |
| `CORS_ORIGINS` | Comma separated allowed browser origins |
| `GEMINI_API_KEY` | Optional AI report integration |
| `BACKEND_API_URL` | Frontend server proxy target, defaults to local port 8000 |
| `NEXT_PUBLIC_WS_URL` | Optional WebSocket URL override at frontend build time |

Exchange credentials can be configured per account in the dashboard. Treat the database, logs, and backups as sensitive.

## API explorer

<details>
<summary>Show common endpoints</summary>

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Service and database status |
| `POST` | `/api/auth/register` | Create an account |
| `POST` | `/api/auth/verify` | Verify an email code |
| `POST` | `/api/auth/login` | Sign in |
| `GET` | `/api/balances`, `/api/positions` | Account portfolio |
| `GET` | `/api/trades`, `/api/trades/export` | Trade history and CSV export |
| `GET`, `PUT` | `/api/config` | Account settings |
| `POST` | `/api/orders` | Submit an order in the account's configured mode |
| `POST` | `/api/backtest/run` | Run a backtest |
| `GET` | `/api/ws-ticket` | Obtain a short lived WebSocket ticket |
| `WS` | `/ws?ticket=…` | Receive market and authorized account updates |

Use the FastAPI OpenAPI interface at [localhost:8000/docs](http://localhost:8000/docs) for request schemas. Protected routes require a bearer token.

</details>

## Testing

The focused security tests use temporary SQLite databases and test credentials. From the repository root, install the test tools and run them explicitly.

```powershell
python -m pip install pytest pytest-asyncio
python -m pytest -q test_security_phase39.py test_http_tenant_security.py
```

Frontend checks can be run from `frontend/`.

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

Some older backend scripts use local database paths or external services. Review them before running a broad test suite.

## Deployment

<details>
<summary>Docker Compose and Nginx</summary>

The Compose file defines a backend, frontend, and Nginx reverse proxy. Review the mounted database files and environment configuration before starting containers. Use a dedicated deployment directory and back up existing data.

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose logs -f backend
```

Open [localhost](http://localhost) for the proxy, or [localhost:3000](http://localhost:3000) for the frontend. Configure TLS and restrict network access before exposing the service to the internet.

</details>

<details>
<summary>Optional C++ quant engine</summary>

The Python implementation is available as a fallback when the native executable cannot start. The Windows build script is in `quant_engine_cpp/build.ps1` and requires `g++`. Native binaries must match the host architecture and runtime.

</details>

## Further reading

- [Interview and architecture guide](INTERVIEW_PREP_GUIDE.md)
- [Frontend UI redesign guide](Antigravity_TradingBot_UI_Redesign_Guide.md)

---

**Trading risk** — This project is for development and research. Cryptocurrency trading can result in substantial losses. Review risk limits, exchange behavior, and deployment security before enabling live trading.
