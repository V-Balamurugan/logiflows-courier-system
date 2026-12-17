# Phase 19-R — Render Step-by-Step Deployment Guide

**Deployment Status:** `LOCAL VERIFIED` / `DEPLOYMENT READY` (External cloud creation awaits owner account credentials & approval; **do not deploy without explicit authorization**).

---

## 1. Render Free Blueprint Configuration (`render.yaml`)

- **Branch:** `deploy/backend-render`
- **Runtime:** Python (`3.12.7`)
- **Plan:** `free` (`512 MB` RAM, `0.1` CPU, sleeps after `15 min` inactivity, `750` workspace instance hours/month)
- **Root Directory:** `backend`
- **Build Command:** `pip install --no-cache-dir -r requirements.txt`
- **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"`
- **Health Check Path:** `/live` (zero-DB liveness probe so health pings never keep Neon awake)
- **Auto-Deploy:** `false` (manual release verification first)

---

## 2. Step-by-Step Manual Render Deployment Checklist

1. **Create/Sign in to Render:** Open <https://dashboard.render.com>.
2. **Connect GitHub Repository:** Link `https://github.com/V-Balamurugan/logiflows-courier-system`.
3. **Select Blueprint or Web Service:**
   - Recommended: **New → Blueprint**, select repository & branch **`deploy/backend-render`** (reads root [`render.yaml`](../render.yaml)).
   - Or manually choose **New → Web Service**, branch **`deploy/backend-render`**, Root Directory **`backend`**, Runtime **Python 3**, Instance Type **Free**.
4. **Verify Commands:**
   - Build: `pip install --no-cache-dir -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"`
   - Health Check Path: `/live`
5. **Configure Secret Environment Variables** (Render Dashboard → Environment, see `docs/RENDER_ENVIRONMENT_VARIABLES.md`):
   - `SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `ALLOWED_HOSTS`, `WORKER_TRIGGER_SECRET`
   - `FIREBASE_PROJECT_ID=logflows-73798`, `FIREBASE_DATABASE_URL`, and `FIREBASE_CREDENTIALS_FILE` (`/etc/secrets/firebase-credentials.json` via Render **Secret Files**) or `FIREBASE_CREDENTIALS_JSON`
6. **Run Controlled Database Migrations (Before Opening Traffic):**
   - From Ubuntu or Windows terminal:
     ```bash
     # Windows PowerShell
     cd backend
     $env:DATABASE_MIGRATION_URL="postgresql+psycopg://<NEON_USER>:<NEON_PASS>@<DIRECT_NEON_HOST>/neondb?sslmode=require"
     python scripts/migrate.py
     ```
     ```bash
     # Ubuntu / macOS
     cd backend
     export DATABASE_MIGRATION_URL="postgresql+psycopg://<NEON_USER>:<NEON_PASS>@<DIRECT_NEON_HOST>/neondb?sslmode=require"
     python3 scripts/migrate.py
     ```
7. **Deploy Service (After Owner Approval):** Trigger manual deploy in Render Dashboard, inspect build & runtime logs, and record the generated `https://<service>.onrender.com` URL.
8. **Verify Deployed Endpoints:**
   - `GET https://<service>.onrender.com/live` → `{"status":"ok", ...}` (HTTP `200`)
   - `GET https://<service>.onrender.com/health` → `{"status":"healthy","database":"connected", ...}` (HTTP `200`)
   - `GET https://<service>.onrender.com/ready` → `{"ready":true,"alembic_revision":"6a7b8c9d0e1f", ...}` (HTTP `200`)
9. **Frontend Connection Contract (Vercel Team):**
   - Notice [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) automatically appends `/api/v1` to `getApiBaseOrigin()`.
   - Therefore configure **Vercel Environment Variable without `/api/v1` suffix**:
     ```env
     VITE_API_BASE_URL=https://<actual-render-service>.onrender.com
     VITE_ENABLE_DEMO_CREDENTIALS=false
     VITE_ENABLE_DEMO_FEATURES=false
     ```
     (Adding `/api/v1` to `VITE_API_BASE_URL` would cause duplicate `/api/v1/api/v1/...` paths unless stripped by client helper — keep origin-only!)
10. **Cold-Start Frontend Behavior:** First API request after 15m sleep may take `30s–60s`; `client.ts` uses `45s` timeout, shows `ColdStartStatusBanner`, and safely retries only `GET`/`HEAD`/`OPTIONS` or explicit `Idempotency-Key` requests.
