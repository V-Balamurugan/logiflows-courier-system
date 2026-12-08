# Unified Background Worker Guide — LogiFlows Global Limited

## Architecture (`backend/app/services/platform_worker.py`)
`PlatformWorker` coordinates asynchronous processing across one or more worker containers using PostgreSQL `SKIP LOCKED` (`platform_background_jobs`) and lease-based crash recovery (`lease_expires_at`).

### Job Types & Priority Ordering
Lower priority integers execute first:
1. `EVENT_NOTIFICATION_DISPATCH` / `NOTIFICATION_DELIVERY`
2. `WEBHOOK_DELIVERY`
3. `ETA_RECALCULATION` (ML ETA / delay checks)
4. `EXCEPTION_DETECTION` (stale GPS, escalated SLA breaches)
5. `RETENTION_CLEANUP`

### Existing Domain Worker Preservation
- `DispatchWorker.tick()` (GPFD proximity waves & 900s escalation) and `MLWorker.run_once()` remain preserved and are invoked safely inside `PlatformWorker.run_once(...)` sweeps.
- Worker heartbeats (`worker_heartbeats` table) record `worker_id`, `hostname`, `pid`, `processed_count`, `failed_count`, and `last_heartbeat_at`.

### Running Workers
- Single sweep (CLI / CI / manual health check):
  ```bash
  python -m app.cli run-platform-worker --once
  ```
- Continuous production container (`docker-compose.prod.yml` / `docker-compose.multi.yml`):
  ```bash
  python -m app.cli run-platform-worker --interval 2.0
  ```
- Authorized API trigger (`SUPER_ADMIN` only): `POST /api/v1/system/workers/run-once`.
