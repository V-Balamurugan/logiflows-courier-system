# Phase 17 — Architecture Audit & Baseline Measurement Report

**Project:** LogiFlows Global Limited  
**Audit Date:** December 7, 2026  
**Baseline Branch / Commit:** `phase-16/intelligent-eta-delay-prediction` (`8cd7e99f7503fee1c08dc995b1d4a4c9d18ea686`, CI Run `47784741394`)  
**Target Branch:** `phase-17/reliable-scalable-logistics-automation`  

---

## 1. Host Environment & Measured Baseline Metrics (`benchmark_phase17.py`)

- **Host:** `Windows-11-10.0.26300-SP0`, Python `3.14.7`, `8` CPU cores, `8.0 GB` RAM (SQLite local snapshot containing `2,284` orgs, `2,238` Tamil Nadu logistics companies, `2,375` branches, `11,514` users, `6,923` vehicles, `553` parcels).

| Endpoint / Workload | Baseline Outcome | Baseline Min | Baseline Median | Baseline P95 | Baseline Max | Identified Root Cause |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `GET /api/v1/branches/?limit=50` | `200` | `1217.23 ms` | **`1410.90 ms`** | **`1702.65 ms`** | `1723.20 ms` | Excess ORM relationship loading / missing narrow aggregate queries |
| `GET /api/v1/analytics/dashboard` | `200` | `213.27 ms` | `220.96 ms` | `224.09 ms` | **`1869.79 ms`** | `parcel_q.all()` loads full ORM entities + 9 sequential queries without TTL cache |
| `GET /api/v1/ml/delay-risks?page=1&page_size=20` | `200` | `196.19 ms` | `208.24 ms` | `387.83 ms` | `639.06 ms` | Synchronous per-parcel `predict_for_parcel()` commits on missing predictions |
| `GET /api/v1/lifecycle/operations-center` | `200` | `81.23 ms` | `89.45 ms` | `96.76 ms` | `486.05 ms` | Batch-optimized in 15.99; benefits from composite `(organization_id, created_at)` indexes |
| `GET /api/v1/centralized/companies?page=1&page_size=20` | `200` | `68.91 ms` | `86.71 ms` | `97.60 ms` | `2221.37 ms` | Cold query + uncached 2,238-org aggregate counts |
| `GET /api/v1/notifications?limit=50` | `200` | `44.80 ms` | `50.22 ms` | `56.87 ms` | `136.61 ms` | Uses `ix_notif_user_unread_created`, lacks server pagination/search/channel/retry metadata |
| **40-worker Concurrency (`120` requests)** | `0.0%` err | — | `1446.36 ms` | **`6004.67 ms`** (`p99: 6414.63 ms`) | `6848.92 ms` | `13.15 req/s` (`9.124s` total); `/api/v1/analytics/dashboard` spikes `4.9–7.3s` under load |

- **Query Plan Baseline Finding (`parcels_org_status`):** `SEARCH parcels USING INDEX ix_parcels_booking_organization_id` followed by `USE TEMP B-TREE FOR ORDER BY` due to missing `(booking_organization_id, created_at)` composite index.

---

## 2. Service-by-Service Reliability & Scalability Audit

| Subsystem | Current Implementation | Database & External Dependencies | Transaction / Concurrency / Idempotency Status | Horizontal Scaling Limitations & Phase 17 Action |
| :--- | :--- | :--- | :--- | :--- |
| **Domain Events & Transactional Outbox** | `DispatchOutboxEvent` only covers GPFD auto-dispatch; state machine & lifecycle emit direct SSE/side effects. | `dispatch_outbox_events` | No versioned schema envelope, no claim leases, no exponential jitter backoff, no DLQ/replay across general parcel lifecycle. | Introduce unified `DomainOutboxEvent` (`event_id`, `schema_version`, `correlation_id`, leases, retries, DLQ, replay, retention cleanup) written inside every critical transaction. |
| **Background Workers (`DispatchWorker`, `MLWorker`)** | Two separate pollers (`run_once`) invoked via CLI or single-process asyncio loop. | PostgreSQL `SKIP LOCKED` on `dispatch_jobs` & `ml_background_jobs`. | Lease recovery exists; lacks shared `WorkerHeartbeat`, `PlatformBackgroundJob`, job timeouts, priority tiers, and dead-letter admin inspection. | Add `PlatformBackgroundJob` + `WorkerHeartbeat` + unified `PlatformWorker` preserving `DispatchWorker` and `MLWorker` domain handlers. |
| **Real-Time SSE (`broadcaster.py`, `tracking.py`, `routes.py`)** | `RouteEventBroadcaster` supports Redis Pub/Sub; `MilestoneBroadcaster` is **100% in-memory**. | `tracking.py` and `routes.py` hold `Depends(get_db)` across `StreamingResponse`! | Zero `Last-Event-ID` replay, zero slow-client bounded buffers, no multi-instance customer tracking propagation. | Close DB sessions immediately before streaming; share events across Redis Pub/Sub + DB outbox `Last-Event-ID` replay; bounded client queues; add `/notifications/stream`. |
| **Notifications (`NotificationService`)** | Synchronous DB insert (`SENT`, `CONSOLE`) inside business flow; basic `/notifications` list/read API. | `notifications` table; unused SMS/email/n8n flags. | `dedup_key` exists; no `NotificationTemplate` (EN/TA), `NotificationPreference`, `NotificationDeliveryAttempt`, `NotificationProviderHealth`, retries, or circuit breakers. | Separate in-app creation from async worker delivery; add EN/TA `Asia/Kolkata` templates, provider circuit breakers, delivery confirmation webhook vs acceptance status, and `/notifications` frontend center. |
| **API Idempotency** | Selective column `idempotency_key` on booking, routes, pickup requests. | Per-table unique strings; no payload hash conflict check (`409`). | Vulnerable to payload mismatch reuse or missing coverage on assignment/custody/manifest/receiving/POD endpoints. | Add centralized `IdempotencyRecord` binding `(actor_user_id, scope, idempotency_key)` + request SHA-256 hash (`409` on mismatch, exact cached reply on replay). |
| **Branch, Analytics & Directory Queries** | `AnalyticsService` loads all `Parcel` rows; `Branches` endpoint loads full entities + counts. | `parcels`, `branches`, `users`, `vehicles`, `logistics_companies`. | Tenant isolation enforced via deps; missing composite indexes and bounded invalidating TTL cache. | Rewrite SQL aggregations (`GROUP BY`), add composite indexes, add tenant-scoped `CacheService` (Redis/memory) w/ post-commit invalidation (never for custody/OTP/locks). |
| **GPS, OSRM & ML Inference** | Every GPS tick can recompute routes/ETA; OSRM LRU/circuit breaker exists; ML runs sync or worker. | `driver_locations`, `agent_presences`, external OSRM, CPU `joblib`. | Cooldown exists on ML `300s`; lacks telemetry cooldown/projection + bounded distance matrix cache + single-flight deduplication. | Add movement/interval thresholds, bounded TTL matrix caching, single-flight request deduplication, loaded ML model caching. |
| **Frontend Bundle & Offline Resilience** | Route pages mostly eager/lazy split (`vendor-react`, `vendor-leaflet`, `index ~313kB`); `@tanstack/react-query` installed; `LiveNavigationPanel` displays offline pill. | LocalStorage auth + SSE `useEventStream`. | No pending-operation idempotency queue for intermittent mobile field networks; basic `Navbar` bell polling. | Add `offlineQueue` for field actions with server reconciliation, live SSE Notification Center + preferences, `/exceptions` & `/system-health` workspaces, mobile `320px+` & accessibility hardening. |
