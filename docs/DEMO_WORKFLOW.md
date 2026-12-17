# End-to-End Tamil Nadu Demonstration Workflow

## Startup Commands (Windows PowerShell)
```powershell
# 1. Backend migrations, validation & standard TN provisioning
cd backend
.\venv\Scripts\alembic.exe upgrade head
.\venv\Scripts\python.exe -m app.cli import-tn-companies --dry-run
.\venv\Scripts\python.exe -m app.cli seed-demo
.\venv\Scripts\python.exe -m app.cli seed-tn --profile standard
.\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# 2. Frontend web portal (new terminal)
cd frontend
npm run dev
```

*(Ubuntu/macOS: use `source venv/bin/activate`, then `alembic upgrade head`, `python -m app.cli ...`, and `uvicorn app.main:app --port 8000`.)*

---

## Live Demonstration Walkthrough
1. **Super Admin Login (`/login`):** Sign in with `superadmin@logiflows.com` (`SuperAdmin@LogiFlows2026!`) or load individual staff accounts from `artifacts/private/demo_credentials.csv`.
2. **Company Selector & Overview (`/dashboard`):** Switch between seeded Tamil Nadu companies in the Header dropdown; confirm KPI cards, Live TN Fleet Map, and Active Deliveries refresh cleanly.
3. **2,238 Company Directory (`/logistics-companies`):** Filter by Courier / City (all 29 cities supported), inspect `Demo GPS Location` badges, and send Origin/Destination directly to Route Planner.
4. **Hubs & Branches Network (`/branch-hubs`, `/branches`):** Inspect the 8 proposed regional hubs, connected branches, 5-tab branch drawer, and road-matrix hub suggestions.
5. **Employees & Fleet (`/employees`, `/vehicles`):** Filter by designation (`Driver`), assign available drivers cleanly, and inspect conflict protection (`HTTP 409`).
6. **Track & Custody + Lifecycle (`/parcels`, `/qr-scanner`, `/linehaul`):** Walk a parcel through QR pickup, sorting, hub consolidation/manifest dispatch, POD confirmation, and cryptographic SHA-256 chain verification (`Verify Custody Chain`).
7. **Dynamic Route Optimization & Live Tracking (`/route-planner`, `/live-tracking`):** Optimize multi-stop Tamil Nadu corridors (Dijkstra / A* / OSRM / OR-Tools), review fuel & cost savings, and run **Demo Mode** telemetry with deviation detection & automatic rerouting.
