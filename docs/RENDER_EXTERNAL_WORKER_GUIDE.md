# Phase 19-R — External Background Worker Operations Guide

Render Free suspends idle web instances after 15 minutes and provides no dedicated always-running background worker dyno at ₹0/month. LogiFlows separates worker execution cleanly using **`BACKGROUND_WORKER_MODE=external`** in [`render.yaml`](../render.yaml).

---

## 1. Running the External Worker (`backend/scripts/run_worker.py` / `deploy/ubuntu/run_worker.sh`)

Run the worker on your existing **Windows** or **Ubuntu** workstation pointed cleanly at the same **Neon PostgreSQL** database (`DATABASE_URL` via `backend/.env`):

### Windows PowerShell
```powershell
cd backend
$env:BACKGROUND_WORKER_MODE="external"
python scripts/run_worker.py --interval 2.0
# Single sweep test:
python scripts/run_worker.py --once
```

### Ubuntu / Linux
```bash
# Option A — Script with environment loader & DB connectivity check:
chmod +x deploy/ubuntu/run_worker.sh
LOGIFLOWS_ENV_FILE=./backend/.env ./deploy/ubuntu/run_worker.sh

# Option B — Direct Python worker wrapper:
cd backend
export BACKGROUND_WORKER_MODE=external
python3 scripts/run_worker.py --interval 2.0
```

---

## 2. Operational Behavior & Safety Guarantees
- **Concurrency & Leases:** `PlatformWorker` uses PostgreSQL transactional claims/leases, idempotency keys, exponential retry backoff, and dead-letter escalation (`OperationalException`).
- **Heartbeat Availability:** The external worker writes `WorkerHeartbeat` rows (`WORKER_HEARTBEAT_STALE_SECONDS=90`), visible in `GET /api/v1/system/health-metrics` (`worker_available: true/false`, `delayed_jobs_count`) and on the `SystemHealthPage` console.
- **No Keep-Alive Traffic:** The external worker talks directly to Neon PostgreSQL and never polls the Render Free web URL, avoiding artificial keep-alive traffic against Render's sleep policy.
- **Worker Offline Degradation:** While no external worker is running, manual-first workflows remain 100% functional via REST APIs; asynchronous outbox notifications & any GPFD auto-dispatch policies wait safely or fall back to manual manager review instead of stranding parcels (`PlatformWorker.is_dispatch_worker_ready(db)`).
