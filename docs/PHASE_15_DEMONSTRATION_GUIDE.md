# Phase 15 Final-Year Project Demonstration Guide

## Setup Verification
1. Backend (Windows PowerShell):
   ```powershell
   cd backend
   .\venv\Scripts\alembic.exe upgrade head
   .\venv\Scripts\python.exe -m app.cli seed-demo
   .\venv\Scripts\python.exe -m app.cli import-tn-companies
   .\venv\Scripts\uvicorn.exe app.main:app --reload
   ```
   (On Ubuntu/Linux replace `.\venv\Scripts\...` with `./venv/bin/...`.)
2. Frontend:
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
3. Optional Local OSRM Road Server (Docker): configure `OSRM_BASE_URL` in `backend/.env` to point to a self-hosted Tamil Nadu/India OSRM instance; public `router.project-osrm.org` is used cleanly for dev testing with automatic circuit-breaker degradation when offline.

## Live Demonstration Walkthrough (`/tn-logistics`)
1. **Demonstration 1 — Company-to-Company Road Route:** Search `Madurai` -> select Origin; search `Coimbatore` -> select Destination -> verify `Demo GPS Location` provenance badge -> click **Optimize Road Route** -> inspect road distance (`km`), duration (`min`), INR cost breakdown, and alternative route cards.
2. **Demonstration 2 — Multi-Stop Optimization Comparison:** Add intermediate stops (`Dindigul`, `Karur`, `Tiruchirappalli`) using `+ Stop` -> click **Optimize Road Route** -> review the **Multi-Stop Optimization Comparison** card (original vs optimized ordering, km saved, min saved, solver runtime).
3. **Demonstration 3 — Coordinate Verification (Non-Destructive):** Select a company -> click **Verify Pin** -> click on Tamil Nadu map or enter verified warehouse coordinates -> save -> confirm original CSV coordinates remain intact while operational status updates to `VERIFIED`.
4. **Demonstration 4 — Live GPS Mode vs Demo Simulation & Deviation Rerouting:** Switch to **Live Tracking & Navigation**:
   - In **Demo Simulation**, click **Start Demo Simulation**, adjust speed (`1x`/`2x`/`4x`), and click **Simulate Off-Route Deviation & Auto Reroute** to show `"Recalculating route..."` + turn-by-turn maneuver panel.
   - In **Real Device GPS** (or `/driver` on mobile browser over HTTPS), authorize browser location access and bind an active route to stream real GPS telemetry to `POST /api/v1/routes/{id}/telemetry`.
5. **Demonstration 5 — Tamil Nadu Boundary Enforcement:** Click outside Tamil Nadu boundary or call `/api/v1/geography/validate-point?lat=12.9716&lng=77.5946` (Bengaluru) -> returns `inside_tamil_nadu: false` and routing rejects out-of-state coordinates cleanly.
6. **Demonstration 6 — Route History & Revisions:** Switch to **Route History** tab -> inspect completed route summary and `RouteRevision` timeline.
