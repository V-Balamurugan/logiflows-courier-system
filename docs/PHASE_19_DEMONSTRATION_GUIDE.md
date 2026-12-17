# Phase 19 — Virudhunagar Prototype Demonstration Guide

**Operational Scope:** `DEPLOYMENT_PROFILE=virudhunagar_prototype` · `ACTIVE_DISTRICTS=VIRUDHUNAGAR` · `ALLOW_INTER_DISTRICT_SHIPMENTS=false` · `LOGISTICS_WORKFLOW_MODE=manual`

---

## 1. Local Full-Stack Startup (Neon + Firebase Connected)

```powershell
# Backend (Windows PowerShell)
cd backend
.\venv\Scripts\alembic.exe -c alembic.ini upgrade head
.\venv\Scripts\python.exe -m app.cli seed-features --min 10
.\venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

```powershell
# Frontend
cd frontend
npm run dev
```

*(Note: Verify `backend/.env` has `DATABASE_URL` & Firebase settings, and `frontend/.env.development.local` has public Firebase Web config for project `logflows-73798`.)*

## 2. Live Sivakasi -> Rajapalayam End-to-End Walkthrough

1. **Customer Booking (`Sivakasi 626123 -> Rajapalayam 626117`):** Verified by GeoJSON point-in-polygon serviceability (`2,185` Virudhunagar vertices); out-of-district bookings reject cleanly with `422` unless configured otherwise.
2. **Manager Review & Manual Pickup Assignment:** Branch Manager reviews the booked shipment on `/parcels` and assigns an eligible branch pickup agent and vehicle (`manual` default workflow).
3. **Pickup, QR Custody & Live RTDB Session:** Delivery agent confirms arrival, scans parcel QR (`PICKED_UP`), starts route (`POST /api/v1/tracking/live-session/start`), syncs GPS to PostgreSQL + Firebase RTDB (`/active_tracking/{org_id}/{session_key}`), and completes origin branch handover.
4. **Linehaul & Last-Mile Delivery + OTP/Signature POD:** Linehaul manifest transfers parcel to Rajapalayam destination branch, last-mile agent completes receiver QR + OTP + signature POD (`DELIVERED`), outbox triggers notification (`FCM`/`IN_APP`), and `end_sessions_for_route` revokes the Firebase RTDB tracking session ACL cleanly.
