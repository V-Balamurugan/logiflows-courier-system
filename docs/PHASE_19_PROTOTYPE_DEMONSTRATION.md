# Phase 19 — Virudhunagar District Prototype Demonstration Guide

> **Scope Profile:** `DEPLOYMENT_PROFILE=virudhunagar_prototype` · `ACTIVE_STATE=TN` · `ACTIVE_DISTRICTS=VIRUDHUNAGAR` · `ALLOW_INTER_DISTRICT_SHIPMENTS=false` · `LOGISTICS_WORKFLOW_MODE=manual`

## 1. Local Demonstration Startup (Windows PowerShell / Dual Server)

```powershell
# 1. Apply migrations & verify zero drift
cd backend
.\venv\Scripts\alembic.exe -c alembic.ini upgrade head
.\venv\Scripts\alembic.exe -c alembic.ini check

# 2. Seed deterministic Virudhunagar prototype dataset (dev/demo only)
.\venv\Scripts\python.exe -m app.cli seed-region --profile virudhunagar_prototype

# 3. Start backend API (default http://localhost:8000)
.\venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

```powershell
# 4. Start frontend SPA (default http://localhost:5173)
cd frontend
npm run dev
```

*(Optional local Firebase Emulator mode: configure `FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099` and `FIREBASE_DATABASE_EMULATOR_HOST=127.0.0.1:9000`, start `firebase emulators:start --only auth,database,storage` inside `firebase/`, and set `AUTH_PROVIDER=hybrid` or `firebase`.)*

## 2. End-to-End Sivakasi -> Rajapalayam Demonstration Walkthrough

1. **Customer Booking (`CUSTOMER` role — Virudhunagar Validated):**
   - Book a parcel from **Sivakasi (626123)** (`9.4533, 77.7980`) to **Rajapalayam (626117)** (`9.4515, 77.5535`).
   - Selecting an out-of-district destination outside Virudhunagar is rejected by `RegionalActivationService` & GeoJSON boundary validation (`ALLOW_INTER_DISTRICT_SHIPMENTS=false`).
   - Pricing Engine computes tariff + GST breakdown (`Decimal` precision) and records quotation/invoice in PostgreSQL.
2. **Manager Review & Manual Pickup Assignment (`ORG_ADMIN` / `BRANCH_MANAGER`):**
   - Inspect booking on `/parcels` / `/assignments`, confirm origin branch (**Sivakasi**) & destination branch (**Rajapalayam**), and manually assign a branch pickup agent & vehicle (`manual` default workflow).
3. **Agent Pickup, Route Navigation & Live Session (`DRIVER` / `PICKUP_AGENT`):**
   - Agent authenticates via Hybrid/Firebase token (`GET /api/v1/auth/me` maps `firebase_uid` cleanly to DB RBAC without trusting client claims).
   - Route dispatch & start open an authorized `FirebaseTrackingSession` (`POST /api/v1/tracking/live-session/start`) and sync `/tracking_acl/{session_key}` + `/active_tracking/{org_id}/{session_key}`.
   - Agent confirms pickup (`QR verification` -> `PICKED_UP`), transports parcel to **Sivakasi Origin Branch**, and branch receives (`AT_ORIGIN_BRANCH`).
4. **Linehaul Dispatch & Live Customer Tracking (`/tracking`):**
   - Manifest created (`Sivakasi Branch` -> `Rajapalayam Branch`), parcel loaded, and truck departs (`IN_TRANSIT`).
   - GPS telemetry (`POST /api/v1/tracking/gps`) persists `DriverLocation` in PostgreSQL and syncs sanitized coordinates to Firebase RTDB (only authorized sender/org/super-admin UIDs have read ACL).
   - Customer views live route progression and timeline updates on `/tracking` (plus Demo Mode clearly flagged as `SIMULATED GPS DATA — DEMO MODE` only when enabled in non-prod).
5. **Destination Receiving, Last-Mile Delivery & POD (`OTP + Signature`):**
   - Destination branch scans & receives parcel -> assigns last-mile agent -> `OUT_FOR_DELIVERY`.
   - Customer or notifications page registers FCM web push token (`POST /api/v1/notifications/devices/register`) and receives outbox push notifications (`NotificationProvider.FCM`).
   - Agent verifies receiver QR, enters OTP, captures receiver signature (`PodService`), and completes the route, automatically revoking active RTDB tracking ACL (`revoked_at` / `status='ENDED'`).
