# Phase 19-R — Backend Environment Variables & Secret Management Reference

> **Security Rule:** All values below for private credentials are safe placeholders only. Never commit `.env`, `.env.*` (non-example), `firebase-adminsdk*.json`, `service-account*.json`, or `serviceAccountKey.json`.

---

## 1. Repository Layout Finding (`smart_postal_system.backend/` vs `backend/`)
- Verified workspace filesystem check confirms **`smart_postal_system.backend/` does NOT exist**; the actual FastAPI backend root directory is **`backend/`** (`Test-Path backend == True`), matching [`render.yaml`](../render.yaml) (`rootDir: backend`).
- If Render Dashboard currently specifies Root Directory `smart_postal_system.backend/`, update it to **`backend`**.

---

## 2. Environment Files Inside `backend/`
| File | Git Tracked | Purpose |
|---|---|---|
| [`backend/.env`](../backend/.env) | **NO (gitignored)** | Private local configuration with active Neon PostgreSQL URL, 58-char JWT `SECRET_KEY`, and local `WORKER_TRIGGER_SECRET` |
| [`backend/.env.example`](../backend/.env.example) | Yes | Public development template with complete safe defaults and `<...>` placeholders |
| [`backend/.env.render.example`](../backend/.env.render.example) | Yes | Render Free template (`rootDir: backend`, dynamic `$PORT`, Neon `-pooler.`, `external` worker, `FIREBASE_STORAGE_ENABLED=false`) |
| [`backend/.env.test.example`](../backend/.env.test.example) | Yes | Isolated Pytest configuration template |

---

## 3. Variable Catalog (`backend/app/core/config.py`)

| Variable | Classification | Type | Required (Render) | Secret? | Safe Example Value | Where to Obtain / Notes | Render Free Recommendation |
|---|---|---|---|---|---|---|---|
| `PROJECT_NAME` | Public Config | `str` | Optional | No | `LogiFlows Global Limited` | Repository default | Keep default |
| `SERVICE_NAME` | Public Config | `str` | Optional | No | `logiflows-backend` | Repository default | Set in `render.yaml` |
| `ENVIRONMENT` | Public Config | `str` | **Required** | No | `staging` / `production` | Deployment target selector | `staging` initially; `production` after launch review |
| `LOG_LEVEL` | Public Config | `str` | Optional | No | `INFO` | Standard Python logging level | `INFO` |
| `API_V1_STR` | Public Config | `str` | Optional | No | `/api/v1` | App API prefix | `/api/v1` |
| `EXPOSE_API_DOCS` | Public Config | `bool` | Optional | No | `false` (`production`) / `true` (`staging`) | Controls `/docs` and `/redoc` | `false` in production |
| `ALLOWED_HOSTS` | Public Config | `str` | **Required** | No | `<your-service>.onrender.com` | Render Dashboard service hostname | Exact Render hostname |
| `DATABASE_URL` | Private Credential | `str` | **Required** | **Yes** | `postgresql+psycopg://<USER>:<PASS>@<POOLER_HOST>/neondb?sslmode=require` | Neon Console -> Connection String (`Pooled`) | Set in Render Secret Env Vars (never commit) |
| `DATABASE_MIGRATION_URL` | Private Credential | `str` | Optional | **Yes** | `postgresql+psycopg://<USER>:<PASS>@<DIRECT_HOST>/neondb?sslmode=require` | Neon Console -> Direct endpoint | Use from local/CI shell when running `scripts/migrate.py` |
| `DB_POOL_MODE` | Public Config | `str` | **Required** | No | `serverless_nullpool` | `config.py` / `session.py` | `serverless_nullpool` for Neon `-pooler.` |
| `DB_CONNECT_TIMEOUT_SECONDS` | Public Config | `int` | Optional | No | `5` | `session.py` (`connect_timeout`) | `5` |
| `DB_QUERY_TIMEOUT_MS` | Public Config | `int` | Optional | No | `15000` | PostgreSQL `statement_timeout` (`ms`) | `15000` (prevents hung requests) |
| `DB_SSL_MODE` | Public Config | `str` | Optional | No | `require` | PostgreSQL TLS mode | `require` |
| `SECRET_KEY` | Private Credential | `str` | **Required** | **Yes** | `<MIN_48_CHAR_RANDOM_HEX>` | `python -c "import secrets; print(secrets.token_hex(32))"` | Generate unique random key in Render Env Vars |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Public Config | `int` | Optional | No | `30` | JWT TTL | `30` (prod) / `60` (dev) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Public Config | `int` | Optional | No | `7` | Refresh JWT TTL | `7` |
| `AUTH_PROVIDER` | Public Config | `str` | **Required** | No | `hybrid` | `jwt` / `firebase` / `hybrid` | `hybrid` during transition; `firebase` when all accounts linked |
| `FIREBASE_ENABLED` | Public Config | `bool` | **Required** | No | `true` | Firebase Spark project setup | `true` |
| `FIREBASE_PROJECT_ID` | Public Config | `str` | **Required** | No | `logflows-73798` | Firebase Console -> Project Settings | `logflows-73798` |
| `FIREBASE_DATABASE_URL` | Public Config | `str` | **Required** | No | `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app` | Firebase Console -> Realtime Database | Exact RTDB URL |
| `FIREBASE_STORAGE_BUCKET` | Public Config | `str` | Optional | No | `logflows-73798.firebasestorage.app` | Firebase Console -> Storage | Keep reference only while Storage disabled |
| `FIREBASE_CREDENTIALS_FILE` | Private Credential | `str` | **Required for Admin writes/tokens** | **Yes (Secret File)** | `/etc/secrets/firebase-credentials.json` | Firebase Console -> Project Settings -> Service Accounts | Upload JSON as Render **Secret File** (preferred) |
| `FIREBASE_CREDENTIALS_JSON` | Private Credential | `str` | Alternative | **Yes** | *(compact JSON string)* | Firebase Service Account JSON | Use if Secret File isn't used |
| `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL` | Security Config | `bool` | Optional | No | `false` | Fail-closed linking guard | `false` (require authenticated `/auth/firebase/link`) |
| `FIREBASE_REALTIME_GPS_ENABLED` | Public Config | `bool` | Optional | No | `true` | Live GPS RTDB sync toggle | `true` |
| `FIREBASE_PUSH_ENABLED` | Public Config | `bool` | Optional | No | `true` | FCM push adapter toggle | `true` |
| `FIREBASE_STORAGE_ENABLED` | Cost/Security Config | `bool` | **Required** | No | `false` | Spark zero-billing guard | Keep **`false`** unless Blaze billing approved |
| `CORS_ORIGINS` | Public Config | `JSON List` | **Required** | No | `["https://<YOUR_VERCEL_APP>.vercel.app"]` | Vercel deployment URL | Explicit HTTPS allowlist (no `"*"` in staging/prod) |
| `DEPLOYMENT_PROFILE` | Regional Config | `str` | **Required** | No | `virudhunagar_prototype` | Regional scope toggle | `virudhunagar_prototype` |
| `ACTIVE_STATE` / `ACTIVE_DISTRICTS` | Regional Config | `str` | **Required** | No | `TN` / `VIRUDHUNAGAR` | GeoJSON district scope | `TN` / `VIRUDHUNAGAR` |
| `ALLOW_INTER_DISTRICT_SHIPMENTS` | Regional Config | `bool` | Optional | No | `false` | Inter-district booking gate | `false` |
| `LOGISTICS_WORKFLOW_MODE` | Operational Config | `str` | **Required** | No | `manual` | `manual` \| `auto` | `manual` (default safe operational mode) |
| `AUTO_PICKUP_ASSIGNMENT_ENABLED` | Operational Config | `bool` | Optional | No | `false` | Automatic dispatch flag | `false` while worker external/offline |
| `ROUTING_PROVIDER` / `OSRM_BASE_URL` | Routing Config | `str` | Optional | No | `osrm` / `https://router.project-osrm.org` | Free road routing endpoint | `osrm` with 2-opt fallback |
| `ORS_API_KEY` | Private Credential | `str` | Optional | **Yes** | *(empty unless ORS enabled)* | openrouteservice.org developer token | Leave blank unless using ORS |
| `ROUTING_SOLVER_TIME_LIMIT_SECONDS` | Resource Guard | `float` | Optional | No | `3.0` | Bounds OR-Tools solver CPU | `3.0` |
| `GPS_UPDATE_INTERVAL_SECONDS` | Cost/GPS Config | `int` | Optional | No | `30` | RTDB write interval throttle | `30` |
| `BACKGROUND_WORKER_MODE` | Worker Config | `str` | **Required** | No | `external` | `external` / `external_worker` / `request_bounded` / `in_process` / `disabled` | `external` (run `scripts/run_worker.py` separately) |
| `WORKER_TRIGGER_SECRET` | Private Credential | `str` | **Required if `/worker/tick` used** | **Yes** | `<MIN_32_CHAR_RANDOM_SECRET>` | `secrets.token_hex(24)` | Set in Render Secret Env Vars |
| `DEFAULT_CURRENCY` | Finance Config | `str` | Optional | No | `INR` | Tariff & invoicing currency | `INR` |
| `PAYMENT_SANDBOX_ENABLED` | Finance Config | `bool` | Optional | No | `true` (`staging`) / `false` (`production`) | Payment adapter sandbox guard | `false` in production |
| `DEMO_DATA_ENABLED` / `DEMO_FEATURES_ENABLED` / `SIMULATED_GPS_ALLOWED` / `EXPOSE_TEST_OTP` | Security Flags | `bool` | **Required** | No | `false` | Non-prod convenience guards | **`false`** on all Render deployments |
| `ML_ENABLED` / `ML_TRAINING_ENABLED` / `ML_SYNTHETIC_TRAINING_ALLOWED` | ML/RAM Guard | `bool` | Optional | No | `true` / `false` / `false` | Render 512 MB memory protection | Keep `ML_TRAINING_ENABLED=false` on Render Free |
| `PORT` | **Render Auto-Injected** | `int` | **Auto by Render** | No | `$PORT` | Injected dynamically at runtime by Render | **Do NOT define in `.env.render.example` or `render.yaml`** |

---

## 4. Import-Ready Render `KEY=VALUE` Template (Non-Secret Preview)
Use [`backend/.env.render.example`](../backend/.env.render.example) directly in Render Dashboard (**Environment → Add from .env**) and fill in the secret placeholders (`SECRET_KEY`, `DATABASE_URL`, `CORS_ORIGINS`, `ALLOWED_HOSTS`, `WORKER_TRIGGER_SECRET`, `FIREBASE_CREDENTIALS_FILE` Secret File).
