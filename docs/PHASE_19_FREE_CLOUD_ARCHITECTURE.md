# LogiFlows Global Limited — Phase 19 Zero-Cost Cloud Architecture

**Branch:** `phase-19/hybrid-cloud-firebase-integration`  
**Target Monthly Infrastructure Cost:** ₹0 / month (academic Virudhunagar prototype within published free-tier quotas)  
**Active Service Region:** `VIRUDHUNAGAR` (`ACTIVE_STATE=TN`, `DEPLOYMENT_PROFILE=virudhunagar_prototype`, manual-first workflow default)

---

## 1. Architecture Overview (Google Cloud Run Replaced by Render Free + Optional Oracle Alternative)

LogiFlows eliminates Google Cloud Run pay-per-use / billing dependencies in favor of a provider-independent, zero-cost hybrid stack:

| Layer | Technology | Hosting Tier | Role & Guardrails |
|---|---|---|---|
| **Frontend SPA** | React 19 + TypeScript + Vite 8 + Tailwind v4 | **Vercel Hobby** (free) | Static asset hosting (`frontend/vercel.json`); 45s cold-start timeout, idempotent-only retries (`isIdempotentRequestConfig`), and wake banner (`ColdStartStatusBanner`) |
| **Backend API** | FastAPI + SQLAlchemy 2.x + Uvicorn (`--workers 1`) | **Render Free** (`render.yaml`, 512 MB RAM, `<1` CPU, 15m idle sleep) | Lazy ML/Joblib/OR-Tools imports keep cold startup at **140.36 MB** WS (**150.46 MB** post-`/health`, **-52.7%** vs **318.21 MB** before) |
| **Optional Always-On Compute** | Docker Compose + ARM64 Python 3.12 + Nginx | **Oracle Cloud Always Free** (`deploy/oracle/`) | Drop-in self-hosted container alternative with continuous dedicated worker container (subject to regional capacity & 7-day idle reclamation rules) |
| **Primary Relational DB** | PostgreSQL (`neondb`) | **Neon Free** (100 CU-hours/mo, 1 GB storage, 5 GB egress, 6h PITR, 5m idle suspend) | Authoritative transactional persistence via `-pooler.` + `NullPool` (`DB_POOL_MODE=serverless_nullpool`), Alembic schema `6a7b8c9d0e1f` |
| **Identity, Live GPS & Push** | Firebase Auth, RTDB (`asia-southeast1`), FCM | **Firebase Spark** (`logflows-73798`) | Strict deny-by-default RTDB rules, `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL=false`, `FIREBASE_STORAGE_ENABLED=false` |
| **Background Worker** | `PlatformWorker` (`backend/app/cli.py` + `platform_worker.py`) | **Existing Ubuntu Host** / **Local** / **Bounded Tick** | Executes PostgreSQL `DomainOutboxEvent` & `PlatformBackgroundJob` without pinning Render Free |
| **Routing & Optimization** | Leaflet + OpenStreetMap + OSRM + ORS + 2-opt/Dijkstra/A* + OR-Tools | Free / Open-Source | Bounded solver (`ROUTING_SOLVER_TIME_LIMIT_SECONDS=3.0`, max `150` stops, automatic 2-opt fallback) |

---

## 2. Configuration-Driven Execution Profiles (`BACKGROUND_WORKER_MODE`)

Configured in [`backend/app/core/config.py`](../backend/app/core/config.py):

- `in_process`: Continuous `_dispatch_worker_loop` inside FastAPI lifespan (local dev / single-host Docker Compose).
- `external_worker` / `external_ubuntu`: Dedicated worker via [`deploy/ubuntu/run_worker.sh`](../deploy/ubuntu/run_worker.sh) or Oracle worker container calling `python -m app.cli run-platform-worker`. API monitors live heartbeats (`WORKER_HEARTBEAT_STALE_SECONDS=90`).
- `request_bounded`: Executes fast noncritical outbox & notification jobs (`PlatformWorker.run_bounded_noncritical`, max `3` jobs / `10` outbox events) inside authorized ticks while skipping heavy `ML_TRAINING` and `GPFD_WAVE` jobs.
- `cloud_scheduler`: Cron-triggered execution on `POST /api/v1/system/worker/tick` guarded by `WORKER_TRIGGER_SECRET` (`hmac.compare_digest`) or `SUPER_ADMIN` JWT/Firebase token.
- `disabled`: Disables background worker polling cleanly.

### Safety Invariant: GPFD Auto-Dispatch Guard
- Manual-first dispatch (`LOGISTICS_WORKFLOW_MODE=manual`, `AUTO_PICKUP_ASSIGNMENT_ENABLED=false`) remains the system default.
- Even if an organization enables `DispatchPolicy.auto_dispatch_enabled=True`, both [`DispatchService.enqueue_for_parcel`](../backend/app/services/gpfd/dispatch_service.py) (unless `force_enable=True`) and [`ParcelService.create_parcel`](../backend/app/services/parcel_service.py) check `PlatformWorker.is_dispatch_worker_ready(db)` first.
- When no continuous worker is active (`request_bounded`, `disabled`, or `external_worker` without a fresh heartbeat), new bookings automatically fall back to manual manager review rather than stranding parcels in an unserviced GPFD queue.

---

## 3. Data Authority & Zero-Cost Compliance Rules
1. **No Synthetic Keep-Alive Pings:** Cold-start sleeping on Render Free is respected via frontend `45s` timeout + `GET`/`HEAD`/`OPTIONS`/`Idempotency-Key` safe retries (`frontend/src/api/client.ts`), never by timed keep-alive traffic.
2. **PostgreSQL Over Temporary Storage / Firebase Storage:** Render's ephemeral disk is never used for operational state; `FIREBASE_STORAGE_ENABLED=false` prevents accidental cloud storage billing.
3. **Virudhunagar First, Statewide Ready:** Active district filtering (`VIRUDHUNAGAR`) operates purely through database/config policy (`RegionActivationPolicy`) without hardcoding district logic into routing or lifecycle services.
