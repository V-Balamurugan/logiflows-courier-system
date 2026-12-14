# Performance Benchmarks & Latency Measurements — LogiFlows Global Limited (Phase 17)

## Measurement Environment & Script
- **Script:** `backend/scripts/benchmark_phase17.py` (invokes `scripts/load_benchmark.py` with `40` concurrent workers / `120` mixed requests).
- **Hardware:** `Windows-11-10.0.26300-SP0`, Python `3.14.7`, `8` CPU cores, `8.0 GB` RAM (SQLite local snapshot with `2,284` orgs, `2,238` Tamil Nadu logistics companies, `2,375` branches, `11,514` users, `6,923` vehicles, `553` parcels).

## Endpoint Latency Comparison (Before vs After Phase 17 Optimizations)

| Workload | Before Median | Before P95 | After Median | After P95 | Root Optimizations Applied |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `GET /api/v1/branches/?limit=50` | `1410.90 ms` | `1702.65 ms` | **`150.37 ms`** | **`156.12 ms`** | Eliminated N+1 `serialize_branch` loop with `serialize_branches_batch` + single-flight `CacheService` |
| `GET /api/v1/analytics/dashboard` | `220.96 ms` | `224.09 ms` | **`47.15 ms`** | **`47.90 ms`** | Replaced full ORM `parcel_q.all()` scans with SQL `GROUP BY` / aggregates + bounded TTL cache |
| `GET /api/v1/ml/delay-risks?page=1&page_size=20` | `208.24 ms` | `387.83 ms` | **`168.28 ms`** | **`178.38 ms`** | Capped synchronous inline ML scoring + delegated bulk ETA updates to worker queue |
| `GET /api/v1/companies?page=1&page_size=50` | — (prev path 404) | — | **`404.31 ms`** | **`432.60 ms`** | Verified canonical TN directory pagination route returning HTTP `200` |
| **40-Worker Concurrency (`120` requests)** | `1446.36 ms` (`13.15 req/s`) | `6004.67 ms` (`p99: 6414.63 ms`) | **`922.15 ms` (`31.31 req/s`)** | **`2127.41 ms` (`p99: 2477.89 ms`)** | **+138% throughput** (`9.124s` -> `3.833s`), `0.0%` errors |

## Database Index & Query Plan Verification
- **Before (`parcels_org_status`):** `SEARCH parcels USING INDEX ix_parcels_booking_organization_id` + `USE TEMP B-TREE FOR ORDER BY`.
- **After (`parcels_org_status`):** `SEARCH parcels USING INDEX ix_parcels_booking_org_created (booking_organization_id=?)` — temporary sort eliminated cleanly by Alembic revision `2b3c4d5e6f7a`.
- Additional composite indexes deployed: `ix_parcels_owner_org_status_created`, `ix_driver_locations_driver_recorded`, `ix_driver_locations_route_recorded`, `ix_notif_user_unread_created`, `ix_outbox_status_attempt`, `ix_pbj_status_prio_sched_lease`.
