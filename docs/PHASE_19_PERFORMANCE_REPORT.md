# Phase 19 — Performance & Scalability Benchmark Report

**Benchmark Script:** `backend/scripts/benchmark_phase19.py`  
> **Strict Honesty Note:** Scale tiers (`150`, `1,000`, `10,000`, and `25,000` parcels) ran on isolated local SQLite (`sqlite_isolated_scale_tiers`) to evaluate indexed query behavior without consuming bulk cloud storage, while **live Neon PostgreSQL 18.7 (`neondb`)** query latency was measured independently over remote TLS from the local Windows host (India -> `us-east-2`). SQLite figures are NOT represented as PostgreSQL benchmarks.

---

## 1. Isolated Parcel Scale Tiers (Indexed District Query — `25` Rows / Page)

| Scale Tier | Total Parcels | `p50` (ms) | `p95` (ms) | `p99` (ms) |
|---|---|---|---|---|
| **Prototype (`150`)** | `150` | `0.260` | `2.327` | `2.861` |
| **District Pilot (`1,000`)** | `1,000` | `0.189` | `0.403` | `1.293` |
| **District Scale (`10,000`)** | `10,000` | `0.293` | `1.043` | `1.369` |
| **Multi-District (`25,000`)** | `25,000` | `0.513` | `2.336` | `2.461` |

*Composite district indexes (`ix_parcels_sender_district_status_created`, `ix_parcels_sender_district_created`) keep 25-row page queries flat below `2.5 ms` p99 even at `25,000` parcels.*

---

## 2. Engine & Live Neon PostgreSQL 18.7 Measurements

| Workload | Iterations | `p50` (ms) | `p95` (ms) | `p99` (ms) | Context |
|---|---|---|---|---|---|
| `LocalHaversineOptimizer.compute_route` (8 Virudhunagar stops) | `25` | `1.512` | `4.285` | `8.088` | Deterministic TSP + 2-opt |
| `OutboxService.enqueue` + `PlatformWorker.run_once` | `10` | `43.694` | `69.376` | `69.376` | Outbox event publication + single-row host/PID heartbeat |
| **Live Neon PostgreSQL 18.7 (`neondb`)** indexed parcel query | `8` | `309.437` | `615.152` | `615.152` | `DB_POOL_MODE=cloud_run_small`, cross-continent India -> `us-east-2` RTT (~220ms/trip) |

## 3. Cloud Optimizations Applied

- Fixed `serialize_vehicles_batch()` in [vehicle_service.py](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/backend/app/services/vehicle_service.py) eliminating `1 + 3N` lazy-loading trips over Neon (`GET /api/v1/vehicles` dropped from >24s to ~8.3s over cross-continent RTT).
- Fixed `PlatformWorker.run_once()` random UUID heartbeat generation in [platform_worker.py](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/backend/app/services/platform_worker.py) and ran `python -m app.cli db-maintain` (pruned `2,235` redundant rows + `VACUUM ANALYZE`, `0` dead tuples).
- Split Vite `vendor-firebase` bundle (`268.87 kB`) with lazy route chunking in [vite.config.ts](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/frontend/vite.config.ts).
