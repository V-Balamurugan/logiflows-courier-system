# Changelog — LogiFlows Global Limited

All notable changes follow [Keep a Changelog](https://keepachangelog.com/) and track verified milestones from `release/v1.0.0-rc.1` through Phase 19 hybrid-cloud integration.

---

## [1.1.0-phase19-rc.1] — Pending Owner Cloud Approval (Branch: `phase-19/hybrid-cloud-firebase-integration`)

- **Base Consolidation:** Built on `phase-18.2/virudhunagar-platform-consolidation` (`671dc2a`), Alembic migration head `6a7b8c9d0e1f`.
- **Rollback Procedure:** Revert web deployment revision in Render/Vercel dashboards; if database rollback is required, restore pre-deploy `pg_dump` or execute audited `alembic downgrade -1` from `backend/scripts/migrate.py`.

### Added
- **Neon PostgreSQL Integration:** SSL enforcement, `-pooler.` `NullPool` selection (`serverless_nullpool`), `connect_timeout=5`, direct `DATABASE_MIGRATION_URL` resolution in [`backend/alembic/env.py`](backend/alembic/env.py), [`backend/scripts/migrate.py`](backend/scripts/migrate.py), and Neon maintenance CLI (`db-maintain`).
- **Firebase Spark Integration (`logflows-73798`):** Hybrid JWT/Firebase ID token verifier (`check_revoked=True`), `firebase_uid` schema migration (`6a7b8c9d0e1f`), explicit `/auth/firebase/link`, authorized ephemeral RTDB GPS sessions + deny-by-default [`firebase/database.rules.json`](firebase/database.rules.json), FCM push adapter + `frontend/public/firebase-messaging-sw.js`, and `FIREBASE_STORAGE_ENABLED=false`.
- **Render Free Backend Readiness (`deploy/backend-render`):** Root [`render.yaml`](render.yaml) (`plan: free`, `rootDir: backend`, `--workers 1`, dynamic `$PORT`), zero-DB `GET /live` liveness endpoint, enriched `GET /ready`, `.github/workflows/backend-render-ci.yml`, and `12` Render operational docs under `docs/RENDER_*.md`.
- **External Worker & Oracle Optional Stack:** Cross-platform [`backend/scripts/run_worker.py`](backend/scripts/run_worker.py), [`deploy/ubuntu/run_worker.sh`](deploy/ubuntu/run_worker.sh), `external` / `request_bounded` worker modes, GPFD readiness guard (`PlatformWorker.is_dispatch_worker_ready`), and optional ARM64 [`deploy/oracle/docker-compose.oracle.yml`](deploy/oracle/docker-compose.oracle.yml).
- **Vercel Hobby Frontend Readiness (`deploy/frontend-vercel`):** `frontend/vercel.json`, split `vendor-firebase` chunk, `45s` Render cold-start timeout + strictly idempotent retries (`isIdempotentRequestConfig`) + `ColdStartStatusBanner`, and `.github/workflows/frontend-vercel-ci.yml`.
- **Repository Governance:** `CONTRIBUTING.md`, `SECURITY.md`, `.editorconfig`, `.github/pull_request_template.md`, Issue template, and expanded `secret_scan.py` + `.gitignore` rules.

### Changed
- **Startup RAM & CPU Optimization:** Deferred `scikit-learn`, `pandas`, `numpy`, `joblib`, and `ortools` imports in `routers/ml.py`, `ml/registry.py`, `routers/reliability.py`, and `ortools_optimizer.py` — reducing `from app.main import app` Working Set from `283.11 MB` to **`140.36 MB`** and post-`/health` from `318.21 MB` to **`150.46 MB`** (`-52.7%`).
- **Safe Firebase Import Handling:** `get_firebase_app()` gracefully handles missing optional `firebase-admin` package instead of failing `/health`.

### Fixed
- Guarded GPFD automatic pickup dispatch against stranding requests when `request_bounded` / `disabled` or unserviced external worker modes are active.
- Preserved unmocked Vitest test speeds (`isColdStartTransientError`) by isolating network cold-start sleep outside JSdom unit mocks.

---

## [1.0.0-rc.1] — Historical Baseline (`phase-18.2/virudhunagar-platform-consolidation` @ `671dc2a`)
- Virudhunagar district prototype consolidation, GeoJSON polygon serviceability, manual-first courier lifecycle, QR custody, GPFD auto-dispatch, Phase 16 ML ETA/delay prediction, Phase 17 transactional outbox + SSE notifications, and Phase 18 Decimal billing/GST invoicing (`alembic` `5e6f7a8b9c0d`).
