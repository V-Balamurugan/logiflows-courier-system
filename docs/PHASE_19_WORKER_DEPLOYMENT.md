# Phase 19 — Background Worker Deployment & Provider-Neutral Execution Modes

Because **Render Free** spins down idle web services after 15 minutes and provides no dedicated always-running background worker process at ₹0/month, LogiFlows decouples HTTP API serving from continuous worker execution via `BACKGROUND_WORKER_MODE` in [`backend/app/core/config.py`](../backend/app/core/config.py) and [`PlatformWorker`](../backend/app/services/platform_worker.py).

---

## 1. Supported Execution Modes

| `BACKGROUND_WORKER_MODE` | Runtime Behavior | GPFD Continuous Dispatch Ready? | Intended Environment |
|---|---|---|---|
| **`in_process`** | FastAPI lifespan runs asyncio `_dispatch_worker_loop` continuously alongside Uvicorn | Yes (`when DISPATCH_ENABLE_BACKGROUND_WORKER=true`) | Local Dev (`docker-compose.yml`), single-node Ubuntu demo |
| **`external_worker`** | API disables in-process loop; external Ubuntu/Oracle worker runs `run-platform-worker` against Neon DB | Yes **only when fresh `WorkerHeartbeat` <= `WORKER_HEARTBEAT_STALE_SECONDS` (`90s`) exists** | Render Free API + external Ubuntu or Oracle worker container |
| **`external_ubuntu`** | Explicit alias for external Ubuntu workstation worker with live heartbeat verification | Yes **only when fresh `WorkerHeartbeat` <= `90s` exists** | Render Free API + academic demo Ubuntu host |
| **`request_bounded`** | `PlatformWorker.run_bounded_noncritical` drains up to `10` outbox events & `3` non-heavy jobs; skips `ML_TRAINING` & `GPFD_WAVE` | **No** (manual-first fallback enforced automatically) | Render Free standalone API with no Ubuntu worker online |
| **`cloud_scheduler`** | Scheduled external HTTP cron tick on `POST /api/v1/system/worker/tick` (requires `WORKER_TRIGGER_SECRET` or `CLOUD_SCHEDULER_ALLOW_OIDC`) | **No** (tick-only) | Legacy cron / Cloud Scheduler trigger |
| **`disabled`** | All background polling disabled; operator can still trigger manual ticks as `SUPER_ADMIN` | **No** (manual-first fallback) | Isolated maintenance / read-only diagnostics |

---

## 2. Running the Existing Ubuntu Machine Worker (`deploy/ubuntu/run_worker.sh`)

[`deploy/ubuntu/run_worker.sh`](../deploy/ubuntu/run_worker.sh) connects cleanly from your existing Ubuntu workstation to Neon PostgreSQL without exposing database credentials in Git:

```bash
chmod +x deploy/ubuntu/run_worker.sh
LOGIFLOWS_ENV_FILE=./backend/.env ./deploy/ubuntu/run_worker.sh
```

What it executes:
1. Exports `BACKGROUND_WORKER_MODE=external_ubuntu` and `DB_POOL_MODE=serverless_nullpool`.
2. Verifies Neon connectivity cleanly via `python -m app.cli check-db`.
3. Launches `python -m app.cli run-platform-worker --interval 2.0`, publishing `WorkerHeartbeat` rows so Render Free `/api/v1/system/health-metrics` and [`SystemHealthPage`](../frontend/src/pages/SystemHealthPage.tsx) report `worker_available: true`.

---

## 3. Security & Reliability Guarantees

- **Transactional Outbox & Leases:** `DomainOutboxEvent` and `PlatformBackgroundJob` persist in PostgreSQL with lease expiration, idempotency keys, exponential backoff retry, and dead-letter escalation (`OperationalException`).
- **Authorized Worker Tick Endpoint:** `POST /api/v1/system/worker/tick` enforces constant-time (`hmac.compare_digest`) `X-Worker-Secret` or `SUPER_ADMIN` JWT/Firebase Bearer authentication (`401` on invalid/missing auth).
- **Safe Manual Fallback:** Whenever `PlatformWorker.is_dispatch_worker_ready(db)` is `False`, parcel booking automatically routes to manual branch manager review instead of stranding shipments in GPFD queues.
