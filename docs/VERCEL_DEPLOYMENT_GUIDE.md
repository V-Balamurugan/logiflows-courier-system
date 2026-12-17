# Phase 19 — Vercel Hobby Frontend Deployment Guide (`deploy/frontend-vercel`)

**Deployment Branch:** `deploy/frontend-vercel` (synchronized cleanly with `phase-19/hybrid-cloud-firebase-integration` and `deploy/backend-render`)  
**Vercel Config:** [`frontend/vercel.json`](../frontend/vercel.json) (`framework: vite`, `buildCommand: npm run build`, `outputDirectory: dist`, SPA rewrite `/(.*) -> /index.html`, security headers + immutable asset cache)

---

## 1. Vercel Project Setup (After Owner Approval)

1. Open <https://vercel.com/new> and connect `https://github.com/V-Balamurugan/logiflows-courier-system`.
2. Select branch **`deploy/frontend-vercel`**.
3. Set **Root Directory** to **`frontend`**.
4. Confirm build overrides match `vercel.json`:
   - Framework Preset: `Vite`
   - Build Command: `npm run build`
   - Output Directory: `dist`

---

## 2. Environment Variables (Vercel Dashboard -> Environment Variables)

> Never store private Firebase Admin credentials or database URLs in `VITE_*` variables!

| Variable | Value | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | `https://logiflows-courier-system-1.onrender.com` | Origin only — [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) appends `/api/v1` automatically |
| `VITE_AUTH_PROVIDER` | `hybrid` (or `firebase`) | Matches backend `AUTH_PROVIDER` |
| `VITE_ENABLE_DEMO_CREDENTIALS` | `false` | Disables quick demo login presets in cloud builds |
| `VITE_ENABLE_DEMO_FEATURES` | `false` | Hides demo simulation toggles in cloud builds |
| `VITE_FIREBASE_API_KEY` | *(Firebase public Web API key)* | From Firebase Console -> Web App |
| `VITE_FIREBASE_AUTH_DOMAIN` | `logflows-73798.firebaseapp.com` | Firebase Auth domain |
| `VITE_FIREBASE_PROJECT_ID` | `logflows-73798` | Firebase project ID |
| `VITE_FIREBASE_DATABASE_URL` | `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app` | Ephemeral RTDB GPS endpoint |
| `VITE_FIREBASE_STORAGE_BUCKET` | `logflows-73798.firebasestorage.app` | Public bucket config |
| `VITE_FIREBASE_MESSAGING_SENDER_ID` | `275019599770` | FCM Web Push sender ID |
| `VITE_FIREBASE_APP_ID` | *(Firebase Web App ID)* | From Firebase Console |
| `VITE_FIREBASE_VAPID_KEY` | *(Firebase Web Push Certificate Key)* | Required only when Web Push FCM is enabled |

---

## 3. Cold-Start & Render Free Compatibility
- [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) enforces `timeout: 45000` (accommodating Render Free's ~30–60s cold wake after 15m idle sleep).
- Safe retries run strictly on idempotent requests (`GET`/`HEAD`/`OPTIONS` or explicit `Idempotency-Key` header) — unguarded `POST` bookings, QR custody scans, delivery confirmations, and payments are **never** replayed automatically.
- `ColdStartStatusBanner` in [`frontend/src/App.tsx`](../frontend/src/App.tsx) informs users smoothly during server wakeup.
- Finally, add the assigned `https://<your-vercel-app>.vercel.app` URL to backend `CORS_ORIGINS` on Render and re-verify browser preflight requests cleanly.
