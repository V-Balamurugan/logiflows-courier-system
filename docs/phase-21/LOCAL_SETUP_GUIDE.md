# LogiFlows Phase 21 — Local Setup Guide

## 1. Prerequisites
- Python **3.12** (recommended for OR-Tools support; host currently runs Python `3.14.7`, where `ortools` is skipped by environment marker and routing degrades gracefully to the local Haversine 2-opt optimizer)
- Node.js + npm (Vite / React 19 / TypeScript)
- Docker Desktop (for `postgres:16-alpine` `logiflows_local`, `redis:7-alpine`, optional `osrm-backend`, and optional `firebase-tools` emulator)

## 2. Standard Local Service Ports
- Frontend (Vite / Docker Nginx): `http://localhost:5173` (Docker also exposes `:3000`)
- Backend FastAPI API: `http://localhost:8000`
- Swagger UI: `http://localhost:8000/docs`
- OpenAPI JSON: `http://localhost:8000/openapi.json`
- ReDoc: `http://localhost:8000/redoc`
- PostgreSQL (`logiflows_local`): `localhost:5432`
- Redis: `localhost:6379`
- Self-hosted OSRM (profile `osrm` / `full`): `http://localhost:5000`
- Firebase Auth Emulator (profile `firebase` / `full`): `localhost:9099` (RTDB `9000`, Emulator UI `4000`)

## 3. Environment Setup (Zero Cloud Dependencies)
1. Copy local templates without activating `.env.production.example`:
   ```powershell
   Copy-Item backend\.env.local.example backend\.env
   Copy-Item frontend\.env.local.example frontend\.env.development.local
   ```
2. Default local credentials in `backend/.env.local.example` target `postgresql+psycopg://logiflows_dev:logiflows_dev_local_only@127.0.0.1:5432/logiflows_local`, `STORAGE_PROVIDER=local`, `ROUTING_PROVIDER=local` (or `osrm` with `OSRM_BASE_URL=http://localhost:5000`).

## 4. Running Natively (PowerShell / Bash)
```powershell
.\scripts\local-dev.ps1 native-backend
.\scripts\local-dev.ps1 native-frontend
.\scripts\local-dev.ps1 worker
```
Linux/macOS equivalent:
```bash
./scripts/local-dev.sh native-backend
./scripts/local-dev.sh native-frontend
./scripts/local-dev.sh worker
```
