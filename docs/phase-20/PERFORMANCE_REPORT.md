# LogiFlows Smart Parcel System — Performance & Scalability Report (Phase 20)

**Benchmark Command:** `$env:ENVIRONMENT="test"; python backend/scripts/benchmark_phase20_ieloe.py`  
**Host Environment:** Windows Workstation, Python `3.14.7`, Pure-Python Solvers (`ROUTING_PROVIDER=local`)

---

## 1. Directly Observed Solver & Dispatch Micro-Benchmarks

| Benchmark Case | Observed Latency | Output Metrics |
|---|---|---|
| Dijkstra Shortest Path (`8` hubs) | `0.019 ms` | `explored=8`, path `['H0', 'H2', 'H7']` |
| A* Geodesic Search (`8` hubs) | `0.034 ms` | `explored=6`, path `['H0', 'H2', 'H7']` |
| Yen's K=3 Shortest Paths (`8` hubs) | `0.111 ms` | `paths=3`, `best_km=74.77` |
| Dijkstra (`32` nodes) | `0.063 ms` | `explored=32` |
| A* Geodesic (`32` nodes) | `0.127 ms` | `explored=34` |
| Schedule-Aware Earliest Arrival (`8` hubs) | `0.243 ms` | `model=MULTI_HOP_REGIONAL`, `hops=3`, `km=90.0` |
| Volumetric FFD Consolidation (`100` parcels) | `0.228 ms` | `batches=4`, `avg_util=88.1%`, `trips_saved=96` |
| Volumetric FFD Consolidation (`500` parcels) | `1.329 ms` | `batches=21`, `avg_util=83.3%`, `trips_saved=479` |
| GPFD Multi-Criteria Score (`20` agents) | `0.147 ms` | Deterministic weighted rank |
| Level-1 Greedy Detour Insertion (`8` stops) | `0.023 ms` | Dynamic route insertion feasibility check |

---

## 2. Architecture & Scalability Controls Verified

- **Indexing (`5e6f7a8b9c0d` & `8d9e0f1a2b3c`):** Composite indexes on district parcel lookups, outbox retry state, warehouse bins (`warehouse_storage_locations`), SLA violations (`sla_violations`), leaves/maintenance guards, and idempotent offline sync `(actor_user_id, idempotency_key)`.
- **Lazy ML/Solver Loading:** Deferred `scikit-learn`/`pandas`/`numpy`/`joblib`/`ortools` imports in `main.py` request handlers keep cold app boot fast.
- **Note on Live PostgreSQL 16 Benchmark:** Because Docker Desktop was paused on the host (`pg_dump`/`psql` unavailable natively), PostgreSQL 16 multi-worker load benchmarking (`benchmark_postgres_phase19.py`) remains unexecuted on this host; unpause Docker Desktop to capture container PG16 latency metrics.
