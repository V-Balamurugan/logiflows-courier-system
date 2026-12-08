# Multi-Instance Scalability Guide — LogiFlows Global Limited

## Stateless Horizontal Architecture
LogiFlows scales horizontally within the proven modular monolith stack without introducing heavy external brokers (`docker-compose.prod.yml` + `docker-compose.multi.yml`):
- **Reverse Proxy (`deploy/nginx/nginx.multi.conf`)**: Uses `least_conn` load balancing across `backend:8000` and `backend-2:8000`, disabling proxy buffering (`proxy_buffering off`, `X-Accel-Buffering no`, `3600s` read/send timeouts) across all SSE routes (`/api/v1/notifications/stream`, `/api/v1/tracking/.../stream`, `/api/v1/tracking/live/...`, `/api/v1/routes/.../stream|events|fleet`, `/api/v1/agents/me/stream`).
- **Multiple Stateless API Replicas (`backend`, `backend-2`)**:
  - `DISPATCH_ENABLE_BACKGROUND_WORKER=false` inside API pods so API containers never duplicate poller loops.
  - Database connections close immediately prior to SSE streaming loops.
  - Read caches (`CacheService`) and SSE fan-out (`MilestoneBroadcaster` / `RouteEventBroadcaster`) share state across containers via **Redis 7**.
- **Multiple Background Workers (`worker`, `worker-2`)**:
  - Both execute `python -m app.cli run-platform-worker --interval 2.0`.
  - PostgreSQL `WITH FOR UPDATE SKIP LOCKED` + lease recovery ensures zero double-claiming of outbox events or background jobs across concurrent workers.
