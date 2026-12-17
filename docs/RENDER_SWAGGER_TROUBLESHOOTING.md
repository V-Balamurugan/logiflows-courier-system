# Render Backend Swagger & OpenAPI Accessibility Troubleshooting Guide

**Platform:** LogiFlows Global Limited  
**Target Service:** FastAPI Backend on Render Free (`deploy/backend-render` / `phase-19/hybrid-cloud-firebase-integration`)  
**Last Updated:** 2026-12-14

---

## 1. Identified Root Causes

When deploying the LogiFlows FastAPI backend on Render, Swagger UI (`/docs`) and OpenAPI schema discovery failed due to a combination of environment policy, OpenAPI route configuration, and host/CSP hardening:

1. **Documentation Disabled in Production Environment (`HTTP_404` on `https://logiflows-courier-system-1.onrender.com/`):**
   - `backend/app/core/config.py` computes `Settings.api_docs_enabled`, which defaults to `False` when `ENVIRONMENT=production` unless `ENABLE_DOCS=true` (or legacy `EXPOSE_API_DOCS=true`) is explicitly set.
   - Live probes against `https://logiflows-courier-system-1.onrender.com/` returned `200` on `/` (`{"docs_url": null, "openapi_url": null}`), `/live`, and `/health`, while `/docs`, `/redoc`, and `/openapi.json` returned `{"detail": "Not Found", "error_code": "HTTP_404", "request_id": "..."}` via `http_exception_handler` in `backend/app/core/exceptions.py`.
2. **OpenAPI Path Mismatch (`/openapi.json` vs `/api/v1/openapi.json`):**
   - `app/main.py` previously set `openapi_url=f"{settings.API_V1_STR}/openapi.json"`, so direct requests to `/openapi.json` (and `/api/v1/docs`) returned **404 Not Found** even when `EXPOSE_API_DOCS=true`.
3. **Unwired `ALLOWED_HOSTS` Enforcement & Render Probe Safety:**
   - `Settings.ALLOWED_HOSTS` existed in configuration templates, but `TrustedHostMiddleware` was not attached in `backend/app/main.py`.
   - `ProbeExemptTrustedHostMiddleware` enforces `ALLOWED_HOSTS` on API/docs routes while keeping Render internal `/live`, `/health`, and `/ready` container probes reachable.
4. **Incompatible Swagger OAuth2 Form Modal (`Authorize` 422 Error):**
   - `backend/app/dependencies/auth_deps.py` previously exposed `OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")`, causing Swagger's Authorize modal to send `x-www-form-urlencoded` requests to a JSON login endpoint (HTTP `422`) and blocking direct Firebase/JWT Bearer token entry.
   - Switched OpenAPI authentication to `HTTPBearer(scheme_name="BearerAuth")` while preserving strict HTTP `401` responses for unauthenticated calls.
5. **Scoped Content Security Policy & Deployment Templates:**
   - Explicit CSP headers were missing for documentation vs API JSON responses, and `render.yaml` / `backend/.env.render.example` omitted explicit `EXPOSE_API_DOCS` and `API_V1_STR` entries.
6. **In-Process Worker Blocking FastAPI Event Loop (`/openapi.json` Timeout):**
   - When `BACKGROUND_WORKER_MODE=in_process` was active, `_dispatch_worker_loop` executed synchronous SQLAlchemy/worker ticks directly on the FastAPI asyncio event loop, stalling `/openapi.json` and API responses during slow DB/network calls.
   - Offloaded `_run_worker_tick` to `asyncio.to_thread(...)` so HTTP/docs traffic remains responsive.

---

## 2. Files Modified

- [`backend/app/core/config.py`](../backend/app/core/config.py) — Added `Settings.allowed_host_list` (normalizing hosts, filtering `<...>` placeholders, and automatically including Render's `RENDER_EXTERNAL_HOSTNAME`) and `Settings.effective_cors_origins` (automatically trusting `RENDER_EXTERNAL_URL` for same-origin Swagger calls) while preserving `EXPOSE_API_DOCS` override semantics and fail-closed `production` defaults.
- [`backend/app/dependencies/auth_deps.py`](../backend/app/dependencies/auth_deps.py) — Replaced `OAuth2PasswordBearer` with `HTTPBearer(scheme_name="BearerAuth", auto_error=False)` + `get_current_token` so Swagger UI Authorize accepts JWT and Firebase Bearer tokens directly while keeping HTTP `401` behavior.
- [`backend/app/main.py`](../backend/app/main.py) — Refactored initialization into `create_application(runtime_settings=...)`, offloaded `_run_worker_tick` via `asyncio.to_thread`, wired `ProbeExemptTrustedHostMiddleware`, configured canonical `/docs`, `/redoc`, and `/openapi.json` alongside backward-compatible `/api/v1/openapi.json` and `/api/v1/docs` redirect when `api_docs_enabled` is true, and applied route-scoped `Content-Security-Policy` headers allowing Swagger/ReDoc CDN assets while keeping strict `default-src 'none'` on JSON API responses.
- [`render.yaml`](../render.yaml) — Added `EXPOSE_API_DOCS: "true"` (documented for staging demo; override to `"false"` for public production).
- [`backend/.env.render.example`](../backend/.env.render.example) — Documented `API_V1_STR=/api/v1` and `EXPOSE_API_DOCS=true` alongside `ALLOWED_HOSTS`.
- [`backend/app/tests/test_phase19_hybrid_cloud.py`](../backend/app/tests/test_phase19_hybrid_cloud.py) — Added Section 33 regression tests verifying enabled/disabled Swagger, OpenAPI `BearerAuth`, ReDoc, CSP headers, `ProbeExemptTrustedHostMiddleware` host enforcement, and preserved auth protection on business routes.

---

## 3. Required Render Environment Variables

For an academic/staging Render deployment where interactive API documentation is intentionally authorized:

```ini
ENVIRONMENT=staging
EXPOSE_API_DOCS=true
API_V1_STR=/api/v1
ALLOWED_HOSTS=<your-render-service>.onrender.com
CORS_ORIGINS=["https://<your-vercel-app>.vercel.app"]
```

If running with `ENVIRONMENT=production` (keeping `DEBUG=false`) and Swagger access is intentionally enabled:

```ini
ENVIRONMENT=production
DEBUG=false
ENABLE_DOCS=true
EXPOSE_API_DOCS=true
API_V1_STR=/api/v1
ALLOWED_HOSTS=logiflows-courier-system-1.onrender.com
```

For `POST /api/v1/auth/login` (and Swagger password testing alongside Firebase ID tokens), set:

```ini
AUTH_PROVIDER=hybrid
```

*(Setting `AUTH_PROVIDER=firebase` intentionally disables `/api/v1/auth/login` and `/api/v1/auth/refresh` with HTTP `400`: `"Local JWT password login is disabled when AUTH_PROVIDER=firebase."`.)*

> Never commit live `SECRET_KEY`, Neon PostgreSQL credentials, `WORKER_TRIGGER_SECRET`, or Firebase service-account JSON into Git.

---

## 4. Accessible Endpoints (When Enabled)

| Purpose | URL Path | Notes |
| --- | --- | --- |
| Service Metadata | `/` | Returns `status`, `docs_url`, and `openapi_url` |
| Render Liveness | `/live` | Zero-DB probe returning HTTP `200` |
| DB + Firebase Health | `/health` | Validates database connectivity (`200` / `503`) |
| Readiness Probe | `/ready` | Validates DB, Alembic head, Redis, and Firebase |
| Swagger UI | `/docs` | Interactive OpenAPI UI (`/api/v1/docs` also redirects here) |
| ReDoc UI | `/redoc` | Alternate reference documentation |
| OpenAPI JSON | `/openapi.json` | Canonical schema used by `/docs` (`/api/v1/openapi.json` also served) |

When `EXPOSE_API_DOCS=false` (or `ENVIRONMENT=production` with `EXPOSE_API_DOCS` omitted), `/docs`, `/redoc`, `/openapi.json`, `/api/v1/docs`, and `/api/v1/openapi.json` all return HTTP `404`.

---

## 5. Security Considerations

- **Production Default Remains Closed:** Leaving `EXPOSE_API_DOCS` unset when `ENVIRONMENT=production` automatically disables `/docs`, `/redoc`, and OpenAPI endpoints (`api_docs_enabled == False`).
- **Protected Endpoints Stay Authenticated:** Enabling `EXPOSE_API_DOCS=true` only exposes schema documentation; protected business routes (`/api/v1/parcels`, `/api/v1/auth/me`, `/api/v1/finance/*`, etc.) continue requiring valid JWT / Firebase tokens (`401`/`403`).
- **Trusted Host Validation:** Setting `ALLOWED_HOSTS` to your exact Render hostname (`<your-service>.onrender.com`) configures Starlette's `TrustedHostMiddleware` to reject untrusted `Host` headers with HTTP `400`.
- **Scoped CSP:** Documentation routes receive a scoped CSP permitting `https://cdn.jsdelivr.net` scripts/styles and Swagger inline initialization, whereas API responses carry `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`.

---

## 6. Verification & Local Regression Results

All regression tests and application checks were executed locally after the final code edit:

- `pytest -v app/tests/test_phase19_hybrid_cloud.py app/tests/test_production_hardening.py app/tests/test_deploy_and_ratelimit.py app/tests/test_config_failfast.py` — See latest run summary below in final report.
- `python backend/scripts/secret_scan.py` — `0 findings`.
- Direct ASGI `TestClient` checks verified `/`, `/live`, `/health`, `/ready`, `/docs`, `/redoc`, `/openapi.json`, `/api/v1/openapi.json`, `/api/v1/docs`, `TrustedHostMiddleware` (`400` on untrusted `Host`), and `401` on protected `/api/v1/parcels` with docs enabled.

---

## 7. Render Redeployment Instructions

1. Push the updated branches to GitHub:
   ```bash
   git push origin phase-19/hybrid-cloud-firebase-integration deploy/backend-render
   ```
2. In Render Dashboard → **Environment**:
   - Confirm `EXPOSE_API_DOCS=true` (or `false` for public production), `API_V1_STR=/api/v1`, and `ALLOWED_HOSTS=<actual-service>.onrender.com`.
   - Confirm `SECRET_KEY`, `DATABASE_URL` (`-pooler.`), `CORS_ORIGINS`, `WORKER_TRIGGER_SECRET`, and Firebase variables are configured as secrets.
3. In Render Dashboard → **Settings**:
   - **Root Directory:** `backend`
   - **Build Command:** `pip install --no-cache-dir -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips="*"` (or `uvicorn main:app --host 0.0.0.0 --port $PORT --workers 1`, supported via `backend/main.py`)
   - **Health Check Path:** `/live`
4. Trigger **Manual Deploy** and verify externally:
   - `curl -i https://<your-service>.onrender.com/live`
   - `curl -i https://<your-service>.onrender.com/health`
   - `curl -i https://<your-service>.onrender.com/openapi.json`
   - Open `https://<your-service>.onrender.com/docs` in a browser.

---

## 8. Remaining Blockers

- **Live Cloud Endpoint Verification Pending Push/Deploy:** Because this local workspace sandbox has no outbound HTTPS access to Render and no live Render hostname was pushed yet, end-to-end live verification against `https://<your-service>.onrender.com` must be run from your network right after `git push` + Render redeploy.
