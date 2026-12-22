# LogiFlows Smart Parcel System — Known Limitations & Host Blockers

This document candidly distinguishes implemented capabilities from verified boundaries and environment-specific host blockers observed during Phase 20 local verification.

---

## 1. Verified Host Blockers (Windows Workstation, 2026-12-20)

| Blocker | Impact | Workaround / Resolution on Target Host |
|---|---|---|
| **Docker Desktop Manually Paused on Host** | `docker info` reports Docker Desktop is paused (`psql`, `pg_dump`, `pg_restore`, and `redis-server` are also absent natively). Consequently, live Docker PostgreSQL 16 + Redis container startup and live PostgreSQL DR scripts were **blocked on this host**, while `docker compose config --quiet` validation, clean SQLite Alembic migrations (`8d9e0f1a2b3c`), SQLite DR (`verify_backup_restore.py`), and all SQLite-backed backend pytest tests executed directly. | Unpause Docker Desktop via Whale tray icon / Dashboard and run `docker compose -f docker-compose.virudhunagar.yml up --build -d` (or `.\scripts\local-dev.ps1 -Command compose-up`). |
| **Python `3.14.7` vs `ortools` Marker** | `backend/requirements.txt` restricts `ortools>=9.8.0; python_version < '3.14'` because upstream Google OR-Tools wheels do not support Python 3.14 yet. Thus `test_ortools_optimizer_execution_and_precedence` in `test_routing_objectives.py` fails on Python 3.14 (`'local_fallback' == 'ortools'`). Application routing still works cleanly via the built-in pure-Python solver (`local_fallback`). | Run inside Python `3.12` (CI / Docker `python:3.12-slim`) for native OR-Tools CP-SAT / routing execution. |

---

## 2. Simulated / External Provider Boundaries (Local Prototype)

- **Routing Provider (`ROUTING_PROVIDER=local`):** External public OSRM / OpenRouteService calls are disabled by default for offline/deterministic local execution; pure-Python Virudhunagar road corridor solver runs locally, and external HTTP OSRM/ORS can be enabled via `.env`.
- **Notifications (`NOTIFICATION_PROVIDER_DEFAULT=CONSOLE`):** SMS, Email, and FCM Web Push default to console/database persistence in non-production when external API keys or Firebase service accounts are absent.
- **Payment Gateway:** Sandbox payment flow simulates order creation/capture when `RAZORPAY_ENABLED=false`.
- **Live Browser Playwright Execution:** Comprehensive `vitest` + React Testing Library (`103` tests) verified all UI modules; live multi-container headless Playwright requires starting the Docker/local stack (currently blocked by paused Docker Desktop on host).
