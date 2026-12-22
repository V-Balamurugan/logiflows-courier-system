# LogiFlows Smart Parcel System — Local Development Guide

**Active Branch:** `phase-20/complete-local-system-development`  
**Default Operational Profile:** `virudhunagar_prototype` (`ACTIVE_DISTRICTS=VIRUDHUNAGAR`)

---

## 1. Local Service URLs

| Service | Local URL | Purpose |
|---|---|---|
| Frontend Web Portal | `http://localhost:5173` | Vite React 19 dev server (`/api` proxied to `http://127.0.0.1:8000`) |
| Docker Nginx Frontend | `http://localhost:3000` | Production-style SPA container (`/api` proxied inside compose) |
| FastAPI Backend API | `http://localhost:8000/api/v1` | REST API + SSE event stream |
| Swagger UI Docs | `http://localhost:8000/docs` | Enabled when `ENABLE_DOCS=true` |
| ReDoc API Docs | `http://localhost:8000/redoc` | OpenAPI reference UI |
| OpenAPI JSON | `http://localhost:8000/openapi.json` | Schema definition |
| PostgreSQL 16 (Compose) | `127.0.0.1:5432` | Relational persistence (`postgres` / `logiflows`) |
| Redis 7 (Compose) | `127.0.0.1:6379` | Rate limiting, SSE Pub/Sub, response caching |
| Firebase Emulator Suite *(optional)* | Auth `9099`, UI `4000`, RTDB `9000` | Offline local emulation via `firebase.json` |

---

## 2. Environment Configuration

Copy the local development templates (never commit private `.env` files):

```bash
cp backend/.env.local.example backend/.env
cp frontend/.env.local.example frontend/.env.local
```

Key local backend settings (`backend/.env.local.example`):
- `ENVIRONMENT=development`
- `ENABLE_DOCS=true`
- `LOGISTICS_WORKFLOW_MODE=manual`
- `DEPLOYMENT_PROFILE=virudhunagar_prototype`
- `ACTIVE_DISTRICTS=VIRUDHUNAGAR`
- `DATABASE_URL=sqlite:///./logiflows.db` *(or `postgresql+psycopg://...` when Postgres is running)*

Key local frontend settings (`frontend/.env.local.example`):
- Leave `VITE_API_BASE_URL` unset or empty when using Vite proxy (`/api/v1` -> `http://127.0.0.1:8000`).
- Set `VITE_FIREBASE_USE_EMULATOR=true` only when running the Firebase Emulator profile.

---

## 3. Startup Commands

### Option A — Native Local Scripts (FastAPI + Vite)

**Windows PowerShell:**
```powershell
.\scripts\local-dev.ps1 -Action migrate
.\scripts\local-dev.ps1 -Action seed
.\scripts\local-dev.ps1 -Action native-backend   # Terminal 1 (http://127.0.0.1:8000)
.\scripts\local-dev.ps1 -Action native-frontend  # Terminal 2 (http://127.0.0.1:5173)
```

**Linux / macOS / WSL:**
```bash
./scripts/local-dev.sh migrate
./scripts/local-dev.sh seed
./scripts/local-dev.sh native-backend   # Terminal 1
./scripts/local-dev.sh native-frontend  # Terminal 2
```

Supported subcommands in both scripts: `up`, `down`, `restart`, `db-only`, `migrate`, `seed`, `worker`, `native-backend`, `native-frontend`, `backup-verify`, `status` (plus `-WithFirebaseEmulator` / `up-firebase`).

### Option B — Full Virudhunagar Docker Compose Stack

Ensure Docker Desktop is running, then run:

```bash
docker compose -f docker-compose.virudhunagar.yml up --build -d
```

Optional Firebase emulator profile:
```bash
docker compose -f docker-compose.virudhunagar.yml --profile firebase up -d
```

### Manual Database Migration & Virudhunagar Seed

```bash
cd backend
alembic upgrade head
python -m app.cli seed-region --profile virudhunagar_prototype
```

> Note: Production safety guards refuse `seed-region` whenever `ENVIRONMENT=production`.
