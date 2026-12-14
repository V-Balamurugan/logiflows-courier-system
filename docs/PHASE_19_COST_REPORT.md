# Phase 19 — Zero-Cost Cloud Cost & Quota Report

> **Disclosure:** Monthly cost figures combine repository configuration (`render.yaml`, `deploy/oracle/docker-compose.oracle.yml`, `frontend/vercel.json`, `backend/app/core/config.py`) with published free-tier provider quotas verified during authoring. **No live cloud billing console API was queried in this workspace.**

---

## 1. Zero-Cost Monthly Budget Allocation (₹0 / Month Academic Prototype)

Google Cloud Run billing dependencies are eliminated cleanly for the Virudhunagar prototype:

| Component | Service & Plan | Monthly Target | Free-Tier Quotas & Guardrails | Exceed / Sleep Behavior |
|---|---|---|---|---|
| **Frontend SPA** | **Vercel Hobby** | **₹0** | Static Vite SPA (`dist/`, `frontend/vercel.json`, split `vendor-firebase` chunk `268.87 kB`) with zero SSR compute cost | Bandwidth / build minute caps per Hobby plan |
| **Backend API** | **Render Free Web Service** (`render.yaml`) | **₹0** | `512 MB` RAM, shared `<1` CPU, `1` Uvicorn worker, `750` free instance hours/mo across workspace | Sleeps after **15 min** inactivity (~30–60s cold wake); workspace free services suspend cleanly if `750h/mo` exhausted (no accidental bill) |
| **Database** | **Neon PostgreSQL Free** | **₹0** | **`100` CU-hours/mo** (up to `2 CU` / `8 GB` RAM), **`1 GB`** storage (up to 10 branches), **`5 GB`** egress/mo, **`6h`** PITR; `-pooler.` + `NullPool` (`serverless_nullpool`), auto-suspends after `5m` idle | Free tier pauses compute/writes when quota reached without unexpected charges |
| **Identity, RTDB & Push** | **Firebase Spark** (`logflows-73798`) | **₹0** | Firebase Auth (email/password + UID linking), RTDB active sessions (`GPS_UPDATE_INTERVAL_SECONDS=30`), FCM Web Push, **`FIREBASE_STORAGE_ENABLED=false`** | Strict deny-by-default RTDB security rules (`firebase/database.rules.json`); SMS/phone MFA disabled |
| **Background Worker** | **Existing Ubuntu Host** (`deploy/ubuntu/run_worker.sh`) | **₹0** | Runs `PlatformWorker` against Neon DB cleanly without pinning Render Free or cloud VMs | Optional; Render falls back to `request_bounded` / manual manager review if worker offline |
| **Always-On Upgrade Option** | **Oracle Cloud Always Free** (`deploy/oracle/`) | **₹0** | Up to `4` Ampere A1 ARM OCPUs / `24 GB` RAM / `200 GB` storage (regional capacity permitting) | Subject to **7-day rolling idle reclamation** if CPU p95 < 20% **and** network p95 < 20% **and** memory p95 < 20% |
| **Maps & Route Optimization** | **OpenStreetMap + Leaflet + OSRM / 2-opt / OR-Tools** | **₹0** | Self-contained 2-opt/Dijkstra/A* + bounded OR-Tools (`ROUTING_SOLVER_TIME_LIMIT_SECONDS=3.0`, max `150` stops) | Zero proprietary per-request map SDK charges |

---

## 2. Safeguards Preventing Accidental Paid Charges
1. `FIREBASE_STORAGE_ENABLED=false` by default in `backend/app/core/config.py` and `render.yaml`.
2. **No Synthetic Keep-Alive Pings:** Never pinging Render Free to bypass the 15-minute idle sleep avoids burning through Render's `750h/mo` workspace hours or Neon's `100 CU-hours/mo` budget.
3. **Cold-Start Tolerance in Frontend:** `frontend/src/api/client.ts` raises timeout to `45000ms` and only retries idempotent reads (`GET`/`HEAD`/`OPTIONS` or explicit `Idempotency-Key`), avoiding duplicate bookings or payment retries while Render wakes up.
4. **Ephemereal Render Filesystem Never Authoritative:** All operational parcels, financial records, custody chains, and jobs live in Neon PostgreSQL (`neondb`).
