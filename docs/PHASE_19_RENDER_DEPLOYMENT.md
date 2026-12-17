# Phase 19 — Render Free Deployment Guide (`render.yaml`)

**Blueprint:** [`render.yaml`](../render.yaml)  
**Target Service Tier:** Render Free Web Service (`runtime: python`, `plan: free`, 512 MB RAM, shared `<1` CPU, auto-sleeps after 15 minutes of inactivity)

---

## 1. Blueprint Configuration Summary

```yaml
services:
  - type: web
    name: logiflows-backend
    runtime: python
    plan: free
    rootDir: backend
    buildCommand: pip install --no-cache-dir -r requirements.txt
    startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"
    healthCheckPath: /health
```

Key design decisions enforced in `render.yaml`:
- **`--workers 1`:** Avoids duplicating Python/ORM process RSS above Render Free's 512 MB limit (`150.46 MB` peak WS at idle/health, `269.45 MB` when ML modules are dynamically loaded).
- **Dynamic `$PORT`:** Bound at runtime by Render (`uvicorn ... --port $PORT`), zero hardcoded ports or public backend URLs.
- **`DB_POOL_MODE=serverless_nullpool`:** Pairs with Neon PostgreSQL `-pooler.` TLS URLs so sleeping web workers do not hold stale connection pools.
- **`BACKGROUND_WORKER_MODE=external_worker`:** Offloads continuous background sweeps cleanly while preserving `POST /api/v1/system/worker/tick` and safe manual fallback if no external worker heartbeat is active.
- **`FIREBASE_STORAGE_ENABLED=false` & `DEMO_DATA_ENABLED=false`:** Enforces zero-cost Spark rules and prevents demo credential leaks.

---

## 2. Pre-Deploy Controlled Migration Procedure (Never Run in Web Startup)

Execute schema migrations cleanly from an authorized terminal or release CI step against Neon PostgreSQL **before** starting/promoting the web revision:

```bash
cd backend
export DATABASE_URL="postgresql+psycopg://<NEON_USER>:<NEON_PASS>@<NEON_POOLER_HOST>/neondb?sslmode=require"
alembic upgrade head
alembic check
```

> Never add `alembic upgrade` or database resets to `render.yaml`'s `startCommand`.

---

## 3. Required Render Secret Dashboard Variables (`sync: false` in `render.yaml`)

Set these in Render Dashboard → Environment (never commit secrets):
1. `SECRET_KEY` (at least 48 random characters)
2. `DATABASE_URL` (Neon PostgreSQL TLS connection string)
3. `CORS_ORIGINS` (`["https://<your-vercel-app>.vercel.app"]`)
4. `ALLOWED_HOSTS` (`<your-service>.onrender.com`)
5. `WORKER_TRIGGER_SECRET` (32+ char shared secret for `/api/v1/system/worker/tick`)
6. `FIREBASE_PROJECT_ID`, `FIREBASE_DATABASE_URL`, `FIREBASE_CREDENTIALS_JSON`

---

## 4. Cold-Start Behavior & Frontend Expectations
- After 15 minutes of zero HTTP requests, Render spins down the free web instance.
- First wakeup request can take ~30–60 seconds; `frontend/src/api/client.ts` uses `timeout: 45000`, emits `logiflows:backend-status` (`waking` / `ready` / `unavailable`) to `ColdStartStatusBanner`, and limits automatic retries strictly to `GET`/`HEAD`/`OPTIONS` or explicit `Idempotency-Key` requests.
- **Render Workspace Quota Note:** Render provides 750 free instance hours/month per workspace; exceeding this suspends free web services until next month (no automatic paid charge on free plan).
