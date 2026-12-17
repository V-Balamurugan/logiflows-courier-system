# Phase 19-R — Firebase Integration (`logflows-73798`)

**Firebase Project ID:** `logflows-73798`  
**Realtime Database:** `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app/`  
**Firebase Storage Posture:** **Disabled** (`FIREBASE_STORAGE_ENABLED=false`) on Spark plan.

---

## 1. Authentication, RTDB & FCM Architecture

| Integration | Implementation | Zero-Cost & Security Guardrails | Status |
|---|---|---|---|
| **Firebase Auth** | [`backend/app/integrations/firebase_auth.py`](../backend/app/integrations/firebase_auth.py) + [`firebase_admin.py`](../backend/app/integrations/firebase_admin.py) | Verifies Firebase ID tokens (`check_revoked=True`), preserves 5-role PostgreSQL RBAC, enforces suspended/inactive user checks, `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL=false` default, supports `/auth/firebase/link`, handles missing `firebase-admin` package gracefully without crashing `/health`. | **Verified (Test Doubles & Auth Flow)** |
| **Firebase Realtime Database (RTDB)** | [`backend/app/integrations/firebase_rtdb.py`](../backend/app/integrations/firebase_rtdb.py) + [`firebase/database.rules.json`](../firebase/database.rules.json) | Stores ephemeral active GPS tracking sessions & ACL only (PostgreSQL owns authoritative parcel states and history); sessions expire & revoke automatically upon stop completion/cancellation; throttled via `GPS_UPDATE_INTERVAL_SECONDS=30`. | **Verified Locally (`rules.test.mjs` written); Live CLI rules deploy pending owner login** |
| **Firebase Cloud Messaging (FCM)** | [`FCMDeviceToken`](../backend/app/models/firebase.py) + [`NotificationHub`](../backend/app/services/notification_hub.py) | Durable outbox delivery, token ownership checks, honest `SENT` status on provider acceptance, auto-revocation on invalid/expired FCM tokens. | **Verified (`test_firebase_rules_rtdb_gps_acl_fcm_and_worker_tick`)** |
| **Firebase Storage** | Disabled (`FIREBASE_STORAGE_ENABLED=false`) | Keeps proof-of-delivery signatures in database columns without relying on Render's ephemeral disk or Spark/Blaze storage charges. | **Verified Disabled (`settings.FIREBASE_STORAGE_ENABLED is False`)** |

---

## 2. Providing Firebase Credentials Safely on Render Free
- Prefer **Render Dashboard → Environment → Secret Files** (`firebase-credentials.json` mounted at `/etc/secrets/firebase-credentials.json`) with `FIREBASE_CREDENTIALS_FILE=/etc/secrets/firebase-credentials.json` (or `FIREBASE_CREDENTIALS_JSON` secret env variable).
- Never store service account JSON in `render.yaml`, frontend `VITE_*` variables, `.env.example`, or Git commits (`.gitignore` excludes `*firebase-adminsdk*.json`, `*service-account*.json`, and `.env*` except `.env.example`).
