# Phase 19 — Hybrid Cloud Deployment Guide (Vercel + Cloud Run + Neon + Firebase)

> **Status Note:** All declarative configs (`frontend/vercel.json`, `deploy/cloudrun/service.yaml`, `deploy/cloudrun/deploy.sh`, `backend/Dockerfile`, `.env.hybrid-cloud.example`, `frontend/.env.example`, `firebase/`) are implemented and locally validated. **External cloud deployment was NOT executed** without project-owner Neon, GCP, Vercel, and Firebase credentials.

## 1. Local Development (Windows & Ubuntu)

### Windows PowerShell / Local Python + Vite
```powershell
cd backend
..\backend\venv\Scripts\alembic.exe -c alembic.ini upgrade head
..\backend\venv\Scripts\python.exe -m app.cli seed-region --profile virudhunagar_prototype
..\backend\venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```
```powershell
cd frontend
npm run dev
```

### Local Firebase Emulator Suite
```bash
cd firebase
firebase emulators:start --only auth,database,storage
```

## 2. Database (Neon PostgreSQL)
1. Provision a Neon PostgreSQL 16 project (`ap-southeast-1` Singapore recommended for Virudhunagar latency).
2. Run `alembic upgrade head` using direct URL (`DATABASE_URL` without `-pooler` for DDL, then configure Cloud Run with `-pooler.` URL and `DB_POOL_MODE=serverless_nullpool`).

## 3. Backend (Google Cloud Run)
1. Store `DATABASE_URL`, `SECRET_KEY`, `WORKER_TRIGGER_SECRET`, and `FIREBASE_CREDENTIALS_JSON` in GCP Secret Manager.
2. Deploy via `deploy/cloudrun/deploy.sh` (`--min-instances=0`, `--max-instances=3`, `--memory=512Mi`, `--cpu=1`, dynamic `${PORT:-8000}`).
3. Create Cloud Scheduler HTTP POST job targeting `https://<CLOUD_RUN_URL>/api/v1/system/worker/tick` every minute.

## 4. Frontend (Vercel)
1. Import repository in Vercel with Root Directory `frontend`, Build Command `npm run build`, Output Directory `dist`.
2. Set `VITE_API_BASE_URL`, `VITE_AUTH_PROVIDER=firebase`, public `VITE_FIREBASE_*` keys, and ensure `VITE_ENABLE_DEMO_CREDENTIALS=false` & `VITE_ENABLE_DEMO_FEATURES=false`.
3. `frontend/vercel.json` handles SPA routing and HTTP security headers.

## 5. Firebase Rules
```bash
firebase deploy --only database,storage --project <YOUR_FIREBASE_PROJECT_ID>
```
