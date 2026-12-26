# Phase 19 — Firebase Architecture Overview

## 1. Boundary of Responsibility (Authoritative Data Rule)

- **Neon PostgreSQL** remains the **single source of truth** for users, roles, organizations, branches, parcels, QR custody chains, OTP/POD proofs, tariffs, invoices, ledger entries, outbox events, and active tracking session ownership.
- **Firebase** handles strictly three cloud-edge concerns:
  1. **Firebase Authentication:** Credential verification, token rotation, and password resets; backend verifies tokens server-side and maps `uid` to `users.firebase_uid` without trusting client claims for role or organization privileges.
  2. **Firebase Realtime Database (RTDB):** Low-latency active delivery GPS fan-out under `/active_tracking/{organization_id}/{session_key}`, access-controlled via server-managed `/tracking_acl/{session_key}` (`firebase/database.rules.json`).
  3. **Firebase Cloud Messaging (FCM):** Push fan-out triggered post-commit from the transactional outbox (`NotificationHub` -> `PlatformWorker` -> `dispatch_fcm_push_for_user`).
  4. **Firebase Storage (Optional):** Rule-protected (`firebase/storage.rules`) for POD imagery (`<= 5 MB`, `image/*`).

## 2. Backend Integration Files

- `backend/app/integrations/firebase_admin.py` — Lazy singleton SDK initializer + non-leaky status reporter.
- `backend/app/integrations/firebase_auth.py` — ID token verifier, UID linker, revocation propagator, non-destructive user migration report.
- `backend/app/integrations/firebase_realtime.py` — PostgreSQL `FirebaseTrackingSession` manager + best-effort RTDB ACL/ping publisher.
- `backend/app/integrations/firebase_messaging.py` — `FCMDeviceToken` lifecycle manager + `dispatch_fcm_push_for_user` (`SENT` status semantics + auto token cleanup).
- `firebase/firebase.json`, `firebase/database.rules.json`, `firebase/storage.rules` — Declarative security rules and local Firebase Emulator Suite configuration (`auth:9099`, `database:9000`, `storage:9199`, `ui:4000`).
