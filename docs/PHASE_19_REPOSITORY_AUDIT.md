# Phase 19 — Hybrid Cloud Migration Repository Audit

**Branch:** `phase-19/hybrid-cloud-firebase-integration`  
**Base Branch:** `phase-18.2/virudhunagar-platform-consolidation` (`671dc2a`)  
**Migration Head Observed on Entry:** `5e6f7a8b9c0d`  
**Target Stack:** React 19 + TypeScript (Vercel) · FastAPI (Google Cloud Run) · Neon PostgreSQL 16 · Firebase Auth / RTDB / FCM

---

## 1. Entry Baseline Results (Observed Directly)

| Check | Exact Result |
|---|---|
| `alembic heads` | `5e6f7a8b9c0d (head)` |
| Full Backend Pytest (`ENVIRONMENT=test`) | `240 passed` in `221.20s`, coverage `80.88%` (`26,511` stmts) |
| Frontend TypeScript (`npx tsc -b`) | Passed (`0` errors) |
| Frontend Component Tests (`vitest run`) | `18` test files passed, `80` tests passed in `21.14s` |

---

## 2. Module Classification Matrix

| Module / File | Classification | Phase 19 Action Taken |
|---|---|---|
| `backend/app/core/config.py` | **Working, integration required** | Preserved Phase 18.2 settings; added `AUTH_PROVIDER`, `FIREBASE_*`, `DB_POOL_MODE`, `BACKGROUND_WORKER_MODE`, fail-closed production guards. |
| `backend/app/database/session.py` | **Working, integration required** | Added Neon `-pooler.` `NullPool` auto-selection, `cloud_run_small` pool cap, and automatic `sslmode=require` on `.neon.tech`. |
| `backend/app/dependencies/auth_deps.py` & `routers/auth.py` | **Working, integration required** | Added `jwt` \| `firebase` \| `hybrid` token verification routing while keeping PostgreSQL RBAC, org/branch isolation, and `tokens_valid_after` authoritative. |
| `backend/app/models/user.py` & `alembic/` | **Working, integration required** | Added non-destructive revision `6a7b8c9d0e1f` adding `users.firebase_uid`, `fcm_device_tokens`, and `firebase_tracking_sessions`. |
| `backend/app/services/route_service.py` & `routers/tracking.py` | **Working, integration required** | Wired `FirebaseRealtimeTrackingService` ACL + ping sync into telemetry ingestion and automatic route completion/cancel revocation. |
| `backend/app/services/notification_hub.py` & `notification_providers.py` | **Working, integration required** | Wired `FCMNotificationAdapter` / `dispatch_fcm_push_for_user` into `WebPushNotificationAdapter`, preserving `SENT` vs `DELIVERED` semantics. |
| `backend/app/main.py`, `routers/reliability.py`, `Dockerfile` | **Deployment blocker for scale-to-zero** | Gated in-process worker loop behind `BACKGROUND_WORKER_MODE=in_process`, added protected `POST /api/v1/system/worker/tick`, updated `Dockerfile` for Cloud Run `${PORT:-8000}`. |
| `frontend/src/api/client.ts` & `AuthContext.tsx` | **Deployment blocker (Vercel -> Cloud Run)** | Added `VITE_API_BASE_URL` origin configuration, Firebase ID token injection/refresh without `/auth/refresh` loops, and password reset flow. |
| `frontend/src/pages/TamilNaduLogisticsPage.tsx`, `RoutesPage.tsx`, `FleetLiveMapPage.tsx`, `BillingAndIntelligencePage.tsx`, `madurai_chennai_case_study.py`, `pickup_dispatch.py`, `pricing_service.py` | **Protected Consolidation (`CONSOL-001`..`006`)** | Preserved strictly (`AWAITING_APPROVAL` in `docs/FEATURE_CONSOLIDATION_DECISIONS.md`). |
| `backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv` | **Protected Dataset Cleanup (`DATA-001`..`002`)** | Preserved strictly (`AWAITING_APPROVAL` in `docs/DATA_CLEANUP_PLAN.md`). |
