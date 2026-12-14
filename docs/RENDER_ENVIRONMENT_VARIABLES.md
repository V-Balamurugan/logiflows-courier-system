# Phase 19-R — Render & Environment Variables Reference

> **Security Rule:** Placeholder values only. Never commit live secrets, database URLs, or Firebase Admin private keys.

## 1. Template Files
- Backend template: [`backend/.env.example`](../backend/.env.example)
- Hybrid cloud template: [`.env.hybrid-cloud.example`](../.env.hybrid-cloud.example)
- Strict production template: [`.env.production.example`](../.env.production.example)
- Render Blueprint defaults: [`render.yaml`](../render.yaml)

## 2. Variable Reference (`backend/app/core/config.py`)

| Variable | Value in Render Free (`render.yaml`) | Purpose / Notes |
|---|---|---|
| `ENVIRONMENT` | `staging` (or `production` once verified) | Enables fail-closed config guards (`validate_production_settings`). |
| `SECRET_KEY` | *(Render Secret, >= 48 chars)* | JWT signing key & artifact HMAC fallback. |
| `DATABASE_URL` | *(Render Secret: Neon `-pooler.` URL)* | Primary pooled PostgreSQL connection (`sslmode=require`). |
| `DATABASE_MIGRATION_URL` | *(Local / CI only: direct non-pooler URL)* | Preferred direct URL inside `alembic/env.py` & `scripts/migrate.py`. |
| `DB_POOL_MODE` | `serverless_nullpool` | Selects SQLAlchemy `NullPool` so Neon suspends cleanly after 5m idle. |
| `DB_CONNECT_TIMEOUT_SECONDS` | `5` | Bounds PostgreSQL handshake wait during cold wakes. |
| `AUTH_PROVIDER` | `hybrid` (or `firebase`) | Controls JWT vs Firebase ID token authentication. |
| `FIREBASE_ENABLED` | `true` | Enables Firebase integration; if `false`, backend runs pure JWT/DB cleanly. |
| `FIREBASE_PROJECT_ID` | `logflows-73798` | Expected Firebase project audience/issuer. |
| `FIREBASE_DATABASE_URL` | *(Render Env: `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app`)* | RTDB endpoint for active tracking sessions. |
| `FIREBASE_CREDENTIALS_FILE` | *(Render Secret File: `/etc/secrets/firebase-credentials.json`)* | Preferred secret-file mount for Firebase Admin SDK (alternative: `FIREBASE_CREDENTIALS_JSON`). |
| `FIREBASE_STORAGE_ENABLED` | `false` | Keeps Storage disabled on Firebase Spark zero-cost tier. |
| `FIREBASE_REALTIME_GPS_ENABLED` / `FIREBASE_PUSH_ENABLED` | `true` | Enables active GPS sync & FCM push via NotificationHub. |
| `GPS_UPDATE_INTERVAL_SECONDS` | `30` | Throttles RTDB GPS writes safely. |
| `DEPLOYMENT_PROFILE` / `ACTIVE_DISTRICTS` | `virudhunagar_prototype` / `VIRUDHUNAGAR` | Locks operational scope to Virudhunagar while keeping 38 districts portable. |
| `LOGISTICS_WORKFLOW_MODE` | `manual` | Enforces manual-first dispatch until continuous worker is active. |
| `BACKGROUND_WORKER_MODE` | `external` | Avoids continuous in-process asyncio workers on Render Free (`external`, `external_worker`, `external_ubuntu`, `request_bounded`, `in_process`, `cloud_scheduler`, `disabled`). |
| `WORKER_TRIGGER_SECRET` | *(Render Secret >= 32 chars)* | Constant-time auth for `POST /api/v1/system/worker/tick`. |
| `CORS_ORIGINS` | `["https://<your-vercel-app>.vercel.app"]` | Explicit frontend origin allowlist (wildcards rejected in prod). |
| `ROUTING_PROVIDER` / `ROUTING_SOLVER_TIME_LIMIT_SECONDS` | `osrm` / `3.0` | Bounded external road routing & solver time limit. |
| `DEMO_DATA_ENABLED` / `DEMO_FEATURES_ENABLED` / `SIMULATED_GPS_ALLOWED` | `false` | Disables synthetic shortcuts on hosted environments. |
