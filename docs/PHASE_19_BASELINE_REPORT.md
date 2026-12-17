# Phase 19 — Entry Baseline Verification Report

**Branch Base:** `phase-18.2/virudhunagar-platform-consolidation` (`671dc2a`)  
**Phase 19 Feature Branch:** `phase-19/hybrid-cloud-firebase-integration`  
**Migration Head on Entry:** `5e6f7a8b9c0d_phase18_2_parcel_district_index`  

---

## 1. Observed Baseline Gate Results (Before Phase 19 Modifications)

| Gate | Command / Environment | Exact Observed Result |
|---|---|---|
| Alembic Migration Head | `alembic heads` | `5e6f7a8b9c0d (head)` |
| Full Backend Pytest + Coverage | `ENVIRONMENT=test pytest -q --cov=app --cov-fail-under=80 backend/app/tests` (SQLite in-memory) | **240 passed, 0 failed**, `15` warnings in `221.20s`; **`80.88%`** line coverage across `26,511` statements |
| Frontend TypeScript Check | `npx tsc -b` | **PASSED** (`0` errors) |
| Frontend Component Suite | `npx vitest run` | **18 test files passed, 80 tests passed** in `21.14s` |

---

## 2. Pre-Existing Operational Blockers & Deviations Identified on Entry

1. **Cloud Run Worker Loop Conflict (`main.py`):** In-process `_dispatch_worker_loop` ran continuously inside lifespan, incompatible with scale-to-zero Cloud Run HTTP instances.
2. **Neon Serverless Pooling (`database/session.py`):** Missing automatic `NullPool` selection for Neon `-pooler.` hosts, missing `sslmode=require` auto-enforcement on `.neon.tech`, and missing bare `postgresql://` -> `postgresql+psycopg://` normalization on Python 3.14.
3. **Worker Heartbeat Row Bloat (`platform_worker.py`):** Default random UUID `worker_id` generated per sweep inserted repetitive rows into `worker_heartbeats` (reached 2,245 rows on Neon before Phase 19 cleanup).
4. **Authentication & RTDB/FCM Plumbing:** Only local HS256 JWT auth, no `users.firebase_uid` mapping, no `firebase-messaging-sw.js` push worker, and Vite build lacked dynamic `VITE_API_BASE_URL` & `vendor-firebase` chunk splitting.
