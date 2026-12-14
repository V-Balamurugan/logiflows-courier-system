# LogiFlows Global Limited — Performance & Concurrency Benchmarking Report

## 1. Benchmark Methodology (`backend/scripts/load_benchmark.py`)

Executed `40` concurrent async HTTP workers x `3` requests (`120` requests total) against the FastAPI ASGI application (`ENVIRONMENT=test`, local SQLite database seeded with `11,502` accounts and `2,238` Tamil Nadu companies) across:
- `GET /health`
- `GET /ready`
- `GET /api/v1/lifecycle/workflow-mode`
- `GET /api/v1/centralized/companies?page=1&page_size=20`
- `GET /api/v1/analytics/dashboard`
- `GET /api/v1/lifecycle/operations-center`

---

## 2. Measured Bottleneck & Optimization Results

### Initial Baseline (Before Optimization)
- **Total Requests / Errors:** `120` requests, `0` errors (`0.0%` error rate)
- **Wall-Clock Duration / Throughput:** `30.275s` (`3.96 req/s`)
- **Latency Distribution:** `median = 3,419.53 ms`, `P95 = 17,316.94 ms`, `P99 = 19,424.02 ms`, `max = 21,247.03 ms`
- **Root Cause Identified:** `build_operations_center_queues` (`backend/app/services/lifecycle_workflow_helpers.py`) executed un-indexed N+1 lazy relationship loads per parcel/manifest plus a full-table `Organization.all()` load (`15,228 ms – 21,182 ms` per call under 40-worker concurrency).

### Post-Optimization Results (After Eliminating N+1 & Full-Org Scans)
Applied `selectinload`/`joinedload` across parcel branches, assignments, handovers, linehaul manifests, and exceptions, filtered out already terminal shipments (`DELIVERED`, `CANCELLED`, `RETURNED_TO_SENDER`), and fetched only referenced `Organization` IDs:
- **Total Requests / Errors:** `120` requests, `0` errors (`0.0%` error rate)
- **Wall-Clock Duration / Throughput:** `12.198s` (`9.84 req/s`, **`2.48x` overall throughput improvement**)
- **Latency Distribution:** `median = 2,647.14 ms`, `P95 = 6,532.87 ms`, `P99 = 9,857.34 ms`, `max = 9,885.20 ms`
- **`GET /api/v1/lifecycle/operations-center` Latency:** Reduced from **`15,228–21,182 ms`** down to **`108–172 ms`** (~100x faster).

---

## 3. PostgreSQL 16 Concurrency & Production Caveats

- Remaining `5–6s` tail latency during SQLite ASGI benchmarking originates from `/api/v1/analytics/dashboard` + single-file SQLite lock serialization under `40` concurrent threads.
- **PostgreSQL 16 Pool Configuration (`backend/app/database/session.py`):** Configured `pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`, `pool_recycle=1800` for non-SQLite production databases.
- **PostgreSQL 16 Concurrency Suites:** `test_concurrency.py` and `test_gpfd_concurrency_and_lifecycle.py` execute directly against PostgreSQL 16 in GitHub Actions `backend-ci`.
- **Proposed Staging Load Targets (Pending Live Staging Host):** `50` concurrent customers + `20` operational staff + `50` GPS streams on PostgreSQL 16 + Redis 7 + 2 Uvicorn workers.
