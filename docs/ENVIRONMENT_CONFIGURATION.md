# LogiFlows Global Limited — Environment Configuration Guide

## 1. Environment Separation Matrix

| Setting | Development (`.env.development.example`) | Staging (`.env.staging.example`) | Production (`.env.production.example`) |
| :--- | :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | `staging` | `production` |
| Database | SQLite or local PostgreSQL 16 | PostgreSQL 16 (`internal-net`) | PostgreSQL 16 (`internal-net`) |
| `LOGISTICS_WORKFLOW_MODE` | `manual` | `manual` | `manual` |
| `AUTO_*` Assignment Flags | `false` | `false` | `false` (requires explicit activation) |
| `DEMO_FEATURES_ENABLED` | `true` | `false` | `false` (enforced fail-fast) |
| `SIMULATED_GPS_ALLOWED` | `true` | `false` | `false` (enforced fail-fast) |
| `EXPOSE_API_DOCS` | `true` | `false` | `false` |
| `EXPOSE_TEST_OTP` | `false` | `false` | `false` (enforced fail-fast) |
| `VITE_ENABLE_DEMO_CREDENTIALS` | `true` | `false` | `false` |
| `VITE_ENABLE_DEMO_FEATURES` | `true` | `false` | `false` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | `60` | `30` |

---

## 2. Fail-Fast Startup Guard Rules (`backend/app/core/config.py`)

When `ENVIRONMENT=production`, Pydantic `validate_production_settings()` aborts application startup on any of:
1. Default, placeholder, or `< 32` char `SECRET_KEY`.
2. Wildcard `*` inside `CORS_ORIGINS`.
3. `sqlite` or weak/placeholder credentials (`logiflows_pass`, `<`) inside `DATABASE_URL`.
4. `EXPOSE_TEST_OTP=True`, `DEMO_FEATURES_ENABLED=True`, or `SIMULATED_GPS_ALLOWED=True`.

When `ENVIRONMENT=staging`, startup aborts if `DATABASE_URL` uses SQLite or `SECRET_KEY` is missing/placeholder/`< 32` chars.

---

## 3. Release Feature Flags Reference

| Flag | Default | Operational Impact |
| :--- | :--- | :--- |
| `LOGISTICS_WORKFLOW_MODE` | `manual` | Keeps customer bookings in manual review and operator dispatch queues unless set to `auto` |
| `AUTO_PICKUP_ASSIGNMENT_ENABLED` | `false` | Enables GPFD background pickup wave offers when `true` |
| `AUTO_LAST_MILE_ASSIGNMENT_ENABLED` | `false` | Enables automated destination last-mile wave offers when `true` |
| `AUTO_BRANCH_SELECTION_ENABLED` | `false` | Skips mandatory manual branch plan review when `true` |
| `AUTO_VEHICLE_ALLOCATION_ENABLED` | `false` | Permits automated linehaul vehicle allocation without manual selection |
| `DEMO_FEATURES_ENABLED` | `false` (prod/staging) | Enables simulation and demonstration APIs/UI strictly outside production |
| `INTELLIGENT_ETA_ENABLED` | `true` | Enables dynamic road ETA calculation via OSRM/ORS/local adapters |
| `EXTERNAL_COURIER_INTEGRATIONS_ENABLED` | `true` | Enables external carrier partner & B2B API webhooks |
| `EMAIL_NOTIFICATIONS_ENABLED` / `SMS_NOTIFICATIONS_ENABLED` | `false` | Controls external email/SMS channel activation |
| `N8N_ENABLED` | `false` | Keeps workflow webhooks optional; never blocks core state transitions |
