# Phase 19 — Cost Optimization & Free-Tier Architecture Report

> **Disclosure:** Cost projections below combine observed configuration limits in this repository (`deploy/cloudrun/service.yaml`, `backend/app/core/config.py`, `frontend/vercel.json`) with standard published hobby/free-tier developer quotas as of project authoring. **No live cloud billing account or usage invoice was queried in this workspace.**

## 1. Cost-Engineered Architecture Decisions

1. **Vercel Hobby Frontend Hosting (Static SPA):**
   - `frontend/vite.config.ts` splits `vendor-firebase` (`268.87 kB`) and lazy-loads route pages so the Vite SPA deploys as purely static edge assets (`frontend/vercel.json`) with zero Next.js SSR compute overhead.
2. **Google Cloud Run Scale-to-Zero (`deploy/cloudrun/service.yaml`):**
   - `autoscaling.knative.dev/minScale: "0"`, `maxScale: "3"`, `cpu: "1000m"`, `memory: "512Mi"`, `containerConcurrency: 20`, `run.googleapis.com/cpu-throttling: "true"`, `UVICORN_WORKERS=1`.
   - Zero always-on VM charges when idle; Cloud Scheduler (`CLOUD_SCHEDULER_ALLOW_OIDC=true`) triggers `POST /api/v1/system/worker/tick` every minute so background outbox/dispatch/ML processing does not pin an idle container (`BACKGROUND_WORKER_MODE=cloud_scheduler`).
3. **Neon Serverless PostgreSQL (`backend/app/database/session.py`):**
   - Auto-selects `NullPool` when `DB_POOL_MODE=serverless_nullpool` or a `-pooler.` host is configured, preventing idle persistent connections from keeping Neon compute awake indefinitely and avoiding connection exhaustion on scale-out.
4. **Firebase Auth, RTDB & FCM Cost Controls:**
   - **RTDB ephemeral active sessions only:** Only `/active_tracking/{org_id}/{session_key}` and `/tracking_acl/{session_key}` are written, auto-revoked via `end_sessions_for_route` / stop completion, and gated by `GPS_UPDATE_INTERVAL_SECONDS=30` (~120 writes/hr per active truck rather than 1 Hz polling).
   - **PostgreSQL remains telemetry & history authority:** `TrackingHistory`, `RouteStop`, `CustodyScan`, and `NotificationRecord` stay in PostgreSQL rather than duplicating high-churn archival tables into Firebase RTDB/Firestore.
   - **FCM Push (`WebPushNotificationAdapter`):** Outbox triggers push notifications without polling; invalid device tokens (`NotRegistered` / `InvalidArgument`) are auto-revoked so dead tokens are not retried.
5. **Zero-Cost Map & Routing Layer:**
   - Uses Leaflet + OpenStreetMap + self-contained OSRM / OpenRouteService / `LocalHaversineOptimizer` / Dijkstra / A* + OR-Tools without paid per-request proprietary map SDK billing.

## 2. Estimated Prototype Monthly Footprint

| Service | Tier Used | Configured Guardrails | Estimated Monthly Cost (Prototype) | Paid Quota Triggers to Monitor |
|---|---|---|---|---|
| **Vercel** | Hobby | Static `dist/` SPA + `vendor-firebase` chunk | ₹0 | Bandwidth/build minute caps or commercial SaaS upgrade |
| **Neon PostgreSQL** | Free / Launch | `NullPool` + `-pooler.`, `sslmode=require`, Virudhunagar prototype subset | ₹0 | Compute hours, storage above free allowance, always-on HA |
| **Google Cloud Run** | Free grant / Pay-as-you-go | `minScale=0`, `maxScale=3`, `512Mi`, `1 vCPU`, `cpu-throttling=true` | ₹0 – ₹250 | High continuous traffic, unthrottled CPU, >free CPU/req/egress |
| **Cloud Scheduler** | Free (up to 3 jobs) | 1-min `/api/v1/system/worker/tick` job | ₹0 | >3 jobs; reduce tick cadence to `*/2` or `*/5` if traffic is idle |
| **Firebase Auth / RTDB / FCM** | Spark (or Blaze budget alert) | Strict deny-by-default rules, `30s` GPS interval, token cleanup | ₹0 – ₹350 | High RTDB concurrent connections / GB downloaded, SMS MFA (disabled) |
| **Estimated Total** | **Academic / Pilot Prototype** | **Budget alerts + quota caps recommended** | **₹0 – ₹600 / month** | — |

## 3. Recommended GCP & Firebase Budget Controls

Before enabling Cloud Run + Blaze in an external owner account:
1. Set a GCP Billing Budget with email/PubSub alerts at **₹200, ₹400, and ₹600** — **important caveat:** cloud budget alerts send notifications only and do not automatically impose hard spending caps or halt traffic/billing.
2. Keep `autoscaling.knative.dev/maxScale: "3"` and `ENVIRONMENT=production` demo/simulation toggles disabled (`SIMULATED_GPS_ALLOWED=false`).
3. Keep `BACKGROUND_WORKER_MODE=cloud_scheduler` and adjust Cloud Scheduler cron interval (`*/1` during live demo, `*/5` when idle) to eliminate unneeded Neon wakeups.
4. Regularly run expired-session cleanup and never store historical parcel archives or PII inside Firebase RTDB.
