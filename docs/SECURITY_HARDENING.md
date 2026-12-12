# LogiFlows Global Limited — Security Hardening Specification

## 1. Credential Remediation Summary

Audited all source, Compose, CI, environment templates, and documentation files using `backend/scripts/secret_scan.py`:
- **Removed** insecure Compose fallback credentials (`AdminPassword2026!`, `SuperAdmin@LogiFlows2026!`, `logiflows_pass`) from `docker-compose.prod.yml`, `docker-compose.staging.yml`, `.env.production.example`, `.env.staging.example`, `backend/.env.example`, and `README.md`.
- **Required explicit environment variables (`${VAR:?...}`)** in `docker-compose.prod.yml` for PostgreSQL, Redis, JWT `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS`, and optional `N8N_ENCRYPTION_KEY`.
- **Disabled insecure legacy n8n env vars** (`N8N_BASIC_AUTH_*`); pinned `docker.n8n.io/n8nio/n8n:1.80.5` behind an optional `n8n` profile and `N8N_ENCRYPTION_KEY`.
- **Git History Note:** Removing hardcoded dev placeholders from current files does not scrub historical commits. Any secret ever exposed outside isolated local development must be rotated immediately before deployment.

---

## 2. Authentication, Session & Brute-Force Protection

- **Password Hashing:** Bcrypt (`get_password_hash`, `12` salt rounds).
- **Access & Refresh Tokens:** Short-lived JWT access tokens (`30 min` recommended in production) + rotating refresh tokens with unique `jti` stored in `revoked_tokens`.
- **Immediate Revocation on Password Change:** `AuthService.change_password` bumps `user.tokens_valid_after`, and `AuthService.refresh_access_token` + `get_current_user` reject both access and refresh tokens issued before `tokens_valid_after`.
- **Account & Org Suspension Enforcement:** Deactivating a user (`is_active=False`) or suspending an organization immediately blocks login, refresh, and API requests (`HTTP 403`).
- **Brute-Force & Rate Limiting:** Sliding-window login throttle (`LOGIN_MAX_FAILED_ATTEMPTS=10`, `LOGIN_LOCKOUT_SECONDS=300`) plus Redis-backed `RateLimitMiddleware` on `/auth/login`, `/auth/register`, `/auth/refresh`, `/employees/accept-invite`, `/tracking/public/*`, and `/confirm-delivery/*`.

---

## 3. Demonstration Isolation & Production Data Privacy

- **Shared Development Password (`Logi@123`) Prohibited in Production:** `seed-demo`, `seed-demo-tn`, `seed-tn`, `cleanup-tn-demo`, `import-tn-ecosystem`, and `reset-demo-passwords` abort with exit code `1` under `ENVIRONMENT=production`.
- **Production Initialization (`init_production_db` / `init-prod-admin`):** Never creates demonstration branches, vehicles, parcels, or sample customer/agent accounts; requires unique passwords `>= 14` characters.
- **Simulated Dispatch & Demo Controls Blocked:** `/api/v1/tn-companies/simulate-dispatch` returns `HTTP 403` when `SIMULATED_GPS_ALLOWED=False` / `ENVIRONMENT=production`. Frontend quick-login buttons and demo GPS panels are excluded when `VITE_ENABLE_DEMO_CREDENTIALS=false` and `VITE_ENABLE_DEMO_FEATURES=false`.
- **OpenAPI Docs:** `/docs`, `/redoc`, and `/openapi.json` are disabled automatically in production (`EXPOSE_API_DOCS=false`).
- **OTP & Log Redaction:** `NotificationService` and `backend/app/core/logging_config.py` scrub `OTP is ******`, `Bearer ...`, and password/token values from structured JSON logs.

---

## 4. Network & Container Security Posture

- PostgreSQL (`5432`), Redis (`6379`), worker, Prometheus/Grafana monitoring ports, and n8n (`5678`) are never exposed publicly in `docker-compose.prod.yml`.
- Only Nginx `reverse-proxy` exposes ports `80` (ACME + `301` HTTPS redirect) and `443` (TLS 1.2/1.3, HSTS, CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`).
- Non-root `appuser` inside backend Dockerfile container; multi-stage minimal frontend Nginx container; zero source bind mounts in production.

---

## 5. Phase 18.2 FastAPI Application Middleware & Privacy Hardening (`backend/app/main.py`)

- **HTTP Security Headers Middleware:** Every API response carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(self), geolocation=(self), microphone=()`, `Cross-Origin-Opener-Policy: same-origin`, `X-Request-Id`, plus HSTS (`Strict-Transport-Security`) when `ENVIRONMENT=production`.
- **Sensitive Cache Prevention:** Responses under `/api/v1/auth`, `/api/v1/finance`, `/api/v1/payments`, `/api/v1/invoices`, `/api/v1/quotations`, `/api/v1/refunds`, and `/api/v1/settlements` enforce `Cache-Control: no-store`.
- **Non-Leaky Exception Handler:** Unhandled application errors return sanitized JSON (`detail` + `request_id`) without leaking Python stack traces, SQL strings, or configuration secrets.
- **Shared Geospatial Serviceability Guard:** `RegionalActivationService.ensure_point_in_serviceable_region` unifies Tamil Nadu bounds and active district polygon checks cleanly across booking, journey, and presence endpoints.
