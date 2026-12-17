# Phase 19 — Hybrid Cloud Migration Plan

## 1. Execution Phases & Dependencies

1. **Phase 19.0–19.1 (Baseline & Cloud Config):** Verify `671dc2a` baseline tests, add non-breaking environment configuration & dependencies (`firebase-admin`, `firebase`).
2. **Phase 19.2 (Neon PostgreSQL Connectivity):** Configure `NullPool` / `cloud_run_small` and TLS enforcement; apply additive Alembic migration `6a7b8c9d0e1f` preserving revisions `71e88bd3018e..5e6f7a8b9c0d`.
3. **Phase 19.3 (Firebase Auth Staged Rollout):**
   - Step A: `AUTH_PROVIDER=jwt` (existing behavior).
   - Step B: `AUTH_PROVIDER=hybrid` (verified Firebase email links `firebase_uid` cleanly without changing PostgreSQL user IDs, roles, or orgs; local JWT still valid during rollout).
   - Step C: `AUTH_PROVIDER=firebase` (strict RS256 Firebase ID tokens; `/auth/refresh` and legacy password `/auth/login` disabled; Cloud Run / Vercel production profile).
   - Rollback: Flip `AUTH_PROVIDER` back to `hybrid` or `jwt` without database schema downgrade.
4. **Phase 19.4 (Firebase Realtime GPS):** Authoritative sessions tracked in `firebase_tracking_sessions`, mirrored to RTDB `/active_tracking/{org_id}/{session_key}` guarded by `/tracking_acl/{session_key}` (`firebase/database.rules.json`), defaulting `GPS_UPDATE_INTERVAL_SECONDS=30` and revoking immediately on completion/expiry.
5. **Phase 19.5 (Firebase Cloud Messaging):** Device tokens stored in `fcm_device_tokens`; `NotificationHub` routes `WEB_PUSH` through `dispatch_fcm_push_for_user`; `UNREGISTERED` tokens auto-revoked cleanly.
6. **Phase 19.6 (Cloud Run Worker & Reliability):** Set `BACKGROUND_WORKER_MODE=cloud_scheduler` invoking `POST /api/v1/system/worker/tick` (authenticated via `X-Worker-Secret` or OIDC) every minute.
7. **Phase 19.7–19.10 (Deployment Config, E2E & Cost Controls):** Deliver `frontend/vercel.json`, `deploy/cloudrun/service.yaml`, `deploy/cloudrun/deploy.sh`, security scans, and honest verification reports clearly distinguishing local/test checks from external cloud provisioning steps requiring owner credentials.
