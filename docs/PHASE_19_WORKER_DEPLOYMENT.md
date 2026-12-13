# Phase 19 — Background Worker & Cloud Scheduler Architecture

## 1. Solving Cloud Run Scale-to-Zero Reliability

An in-process asyncio thread freezes when Cloud Run scales an idle API instance to zero. `BACKGROUND_WORKER_MODE` cleanly selects execution behavior:

- `in_process` (Local dev / Docker Compose): FastAPI lifespan runs `_dispatch_worker_loop` continuously.
- `cloud_scheduler` (Recommended low-cost Cloud Run profile): FastAPI disables background loops inside request containers and exposes `POST /api/v1/system/worker/tick`. Cloud Scheduler triggers this endpoint every 1 minute (e.g., `*/1 * * * *`), executing bounded batches (`PlatformWorker.run_once(db, max_jobs=25)`) synchronously inside an active request lifecycle before returning HTTP 200.
- `disabled`: Disables automatic background ticks during isolated maintenance.

## 2. Security of Worker Endpoint

`POST /api/v1/system/worker/tick` rejects unauthenticated callers (`401`) and accepts either a constant-time (`hmac.compare_digest`) `X-Worker-Secret` matching `WORKER_TRIGGER_SECRET` or a `SUPER_ADMIN` Bearer token.
