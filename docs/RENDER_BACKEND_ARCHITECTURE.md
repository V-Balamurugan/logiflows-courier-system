# Phase 19-R — Render Backend Target Architecture

**Deployment Branch:** `deploy/backend-render`  
**Service Architecture:** Modular Monolith FastAPI Backend on **Render Free** + **Neon PostgreSQL** + **Firebase Spark** + **Vercel Hobby Frontend**

---

## 1. Request & Operational Topology

```text
React 19 + Vite SPA (Vercel Hobby)
  └─ HTTPS REST / SSE (CORS explicit allowlist, /api/v1 prefix)
       └─ FastAPI + Uvicorn (--workers 1, dynamic $PORT, /live + /health + /ready)
            ├─ Business Logic (RBAC 5 roles, Multi-Company, Virudhunagar GeoJSON serviceability)
            ├─ Courier Lifecycle (Manual-First Dispatch, Optional GPFD, QR Custody, Linehaul, POD OTP)
            ├─ Route & ML Services (Lazy OR-Tools 3s cap, 2-opt/Dijkstra/A*, external OSRM/ORS, Lazy ML)
            ├─ Finance Engine (Decimal pricing, GST invoicing, Razorpay/Sandbox adapter, Ledger)
            ├─ Neon PostgreSQL (-pooler. serverless_nullpool TLS; direct DATABASE_MIGRATION_URL for Alembic)
            └─ Firebase Spark (Auth ID tokens, Ephemeral RTDB GPS sessions, FCM Push; Storage disabled)
```

---

## 2. Asynchronous & Worker Separation

```text
Neon PostgreSQL (DomainOutboxEvent + PlatformBackgroundJob + DispatchJob + WorkerHeartbeat)
  ▲
  ├─ Render Web Dyno (HTTP requests, request_bounded safety fallback, /api/v1/system/worker/tick)
  └─ External Ubuntu / Windows Worker (`python scripts/run_worker.py` or `deploy/ubuntu/run_worker.sh`)
       └─ Polls pending jobs, executes DispatchWorker / MLWorker / NotificationHub, updates WorkerHeartbeat
```

1. **No Google Cloud Run Dependency:** Zero GCP Cloud Run or Cloud Scheduler lock-in.
2. **Manual-First Default:** `LOGISTICS_WORKFLOW_MODE=manual`, `AUTO_PICKUP_ASSIGNMENT_ENABLED=false`; GPFD auto-dispatch activates only when company policy enables it **and** `PlatformWorker.is_dispatch_worker_ready(db)` confirms a live worker heartbeat.
3. **Virudhunagar Active, Tamil Nadu Ready:** `ACTIVE_DISTRICTS=VIRUDHUNAGAR`, `ALLOW_INTER_DISTRICT_SHIPMENTS=false` via DB policy + GeoJSON boundary check (`geo_districts` retains all 38 districts as inactive master records).
