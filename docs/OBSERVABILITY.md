# LogiFlows Global Limited — Application Observability & Monitoring Guide

## 1. Structured Logging & Secret Redaction (`backend/app/core/logging_config.py`)

In `staging` and `production`, LogiFlows emits single-line JSON logs containing:
- `timestamp` (UTC ISO-8601), `level`, `service` (`logiflows-backend`), `environment`, `request_id` (`X-Request-Id`), `method`, `path`, `status_code`, and `duration_ms`.
- `SensitiveDataFilter` + `redact_sensitive_text()` automatically mask:
  - `Bearer <jwt>` -> `Bearer [REDACTED_TOKEN]`
  - `OTP is <6digits>` -> `OTP is [REDACTED_OTP]`
  - `password`, `secret_key`, `refresh_token`, `otp_code`, `signature_data` values -> `[REDACTED]`.
- Internal stack traces (`exception`) are suppressed from JSON log output in `ENVIRONMENT=production`.

---

## 2. Health & Readiness Endpoints (`backend/app/main.py`)

- `GET /health`: Non-sensitive liveness check (`status`, `service`, `database`, `environment`, `workflow_mode`). Returns HTTP `503` if SQL execution fails.
- `GET /ready`: Readiness check verifying database SQL connectivity, `alembic_version` revision presence, and `REDIS_URL` ping (`connected` or `not_configured`).

---

## 3. Lightweight Prometheus & Grafana Monitoring (`docker-compose.prod.yml`)

Enable private-loopback monitoring only when ready (`--profile monitoring`):
```bash
docker compose -f docker-compose.prod.yml --profile monitoring up -d prometheus grafana
```
- **Prometheus:** Bound to `127.0.0.1:9090` scraping backend `/health`.
- **Grafana:** Bound to `127.0.0.1:3001` (access via SSH tunnel `ssh -L 3001:127.0.0.1:3001 user@server`, never public firewall!).
- Key signals monitored: API error rates/latencies (`duration_ms`), PostgreSQL connections & backup sidecar exit status, Redis connectivity, `DispatchJob` queue depth, SSE active connections, failed login lockouts (`429`), and GPS telemetry staleness.
