# LogiFlows Global Limited — Firebase Customer Auth Deployment Guide

**Branch:** `feature/phase19-firebase-customer-auth`  
**Firebase Project:** `logflows-73798`  
**Frontend Origin (Vercel):** `https://logiflows-courier-system.vercel.app`  
**Backend Origin (Render):** `https://logiflows-courier-system-1.onrender.com`

---

## 1. Required Manual Steps in Firebase Console (`logflows-73798`)

> The repository implements full Firebase SDK & Admin SDK support, while Firebase Console provider activation must be confirmed in the Firebase dashboard.

1. Open **Firebase Console -> `logflows-73798` -> Authentication -> Sign-in method**:
   - Enable **Email/Password**.
   - Enable **Google** (select support email and save).
2. Open **Authentication -> Settings -> Authorized domains**:
   - Ensure `localhost`, `127.0.0.1`, and `logiflows-courier-system.vercel.app` (plus any active Vercel preview domain if tested directly) are listed.
3. Verify **Authentication -> Templates**:
   - Confirm Email address verification and Password reset templates are active.

---

## 2. Backend Environment Variables (Render)

Set/verify these variables in the Render backend service (`deploy/backend-render` or promoted `phase-19/hybrid-cloud-firebase-integration` branch):

| Variable | Value / Notes |
|---|---|
| `ENVIRONMENT` | `production` |
| `AUTH_PROVIDER` | `hybrid` (supports Firebase Customer Auth + existing Staff JWT `/api/v1/auth/login`) |
| `ENABLE_FIREBASE_AUTH` | `true` |
| `FIREBASE_PROJECT_ID` | `logflows-73798` |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | Full JSON credentials for Firebase Admin SDK (or `FIREBASE_CREDENTIALS_PATH`) |
| `FIREBASE_DATABASE_URL` | `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app/` |
| `DATABASE_URL` | Neon PostgreSQL pooled connection string (`postgresql://...`) |
| `DATABASE_MIGRATION_URL` | Neon PostgreSQL direct connection string (`postgresql://...`) |
| `CORS_ORIGINS` | Includes `https://logiflows-courier-system.vercel.app` |
| `CORS_ORIGIN_REGEX` | `^https://logiflows-courier-system(-[a-z0-9-]+)?\.vercel\.app$` |

Run Alembic migrations against Neon PostgreSQL before traffic cutover (Note: `firebase_uid`, `auth_provider`, `firebase_email_verified`, and `firebase_linked_at` already exist in revision `6a7b8c9d0e1f`):

```bash
cd backend
alembic upgrade head
```

---

## 3. Frontend Environment Variables (Vercel)

Set/verify in Vercel Project Settings (`frontend` root directory):

| Variable | Value / Notes |
|---|---|
| `VITE_API_BASE_URL` | `/api/v1` (proxied via `vercel.json`) or `https://logiflows-courier-system-1.onrender.com/api/v1` |
| `VITE_FIREBASE_API_KEY` | Firebase Web API key for `logflows-73798` |
| `VITE_FIREBASE_AUTH_DOMAIN` | `logflows-73798.firebaseapp.com` |
| `VITE_FIREBASE_PROJECT_ID` | `logflows-73798` |
| `VITE_FIREBASE_STORAGE_BUCKET` | `logflows-73798.firebasestorage.app` |
| `VITE_FIREBASE_MESSAGING_SENDER_ID` | `275019599770` |
| `VITE_FIREBASE_APP_ID` | `1:275019599770:web:d618b7461ee0136b307423` |
| `VITE_FIREBASE_DATABASE_URL` | `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app/` |

---

## 4. Branch & Promotion Guidance

- Development and verification completed on `feature/phase19-firebase-customer-auth` (created from `phase-19/hybrid-cloud-firebase-integration` @ `c486351`).
- Do **not** merge directly into `main` without project owner sign-off.
- After verification, merge `feature/phase19-firebase-customer-auth` into `phase-19/hybrid-cloud-firebase-integration`, and promote to `deploy/backend-render` (Render) and `deploy/frontend-vercel` (Vercel) per repository release policy.
