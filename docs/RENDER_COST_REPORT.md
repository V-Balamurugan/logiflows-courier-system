# Phase 19-R — Zero-Cost Infrastructure Cost & Quota Report

> **Disclosure:** Figures below reflect published free-tier specifications and repository configuration as of project authoring. **No live cloud billing API was queried in this workspace, and ₹0/month assumes traffic stays within free-tier quotas.**

---

## 1. Zero-Cost Stack & Published Free-Tier Conditions

| Component | Service / Tier | Monthly Estimate | Published Free-Tier Limits & Guardrails | Exceed / Inactivity Behavior |
|---|---|---|---|---|
| **Backend API** | **Render Free Web Service** (`render.yaml`) | **₹0** | **`512 MB`** RAM, **`0.1` CPU**, `1` Uvicorn worker, **`750` free instance hours/month** shared across workspace | Auto-spins down after **`15 min`** inactivity (~1 min cold start); free services suspend until next month if `750h/mo` exhausted |
| **Database** | **Neon PostgreSQL Free** | **₹0** | **`100` CU-hours/mo**, **`1 GB`** storage (up to `10` branches), **`5 GB`** egress/mo, **`6h`** PITR, `NullPool` (`serverless_nullpool`) | Compute auto-suspends after `5m` idle; pauses compute/writes when free limits exhausted (no automatic paid charge) |
| **Auth / RTDB / FCM** | **Firebase Spark** (`logflows-73798`) | **₹0** | Auth, ephemeral RTDB GPS sessions (`30s` throttle), FCM push, **`FIREBASE_STORAGE_ENABLED=false`** | Spark tier limits RTDB connections/bandwidth & FCM free quotas; never enable Blaze without owner approval |
| **External Worker** | **Ubuntu / Windows Machine** (`scripts/run_worker.py`) | **₹0** | Uses existing development workstation hardware | Queued background jobs pause cleanly when local machine is offline |
| **Frontend SPA** | **Vercel Hobby** (separate) | **₹0** | Static Vite SPA (`dist/`, zero SSR compute) | Hobby fair-use bandwidth/build limits apply |
| **Routing & Maps** | **OpenStreetMap + OSRM / ORS Free / 2-opt / OR-Tools** | **₹0** | Bounded solver (`3.0s` cap), external public demo / free-tier routing only | Subject to upstream OSRM/ORS rate limits; automatic 2-opt fallback preserves availability |

---

## 2. Explicit Cost-Control Compliance
- Zero paid Render disks, background workers, or Render PostgreSQL add-ons (`postgresql` omitted from `render.yaml`).
- Zero Google Cloud Run resources activated (`deploy/cloudrun/` preserved dormant for reference only).
- Zero synthetic keep-alive traffic pinging Render `/live` to circumvent the 15-minute idle spin-down rule.
- Optional **Oracle Cloud Always Free** upgrade ([`deploy/oracle/docker-compose.oracle.yml`](../deploy/oracle/docker-compose.oracle.yml)) documented for continuous 24/7 cloud uptime if academic evaluation outgrows 15-minute sleep delays.
