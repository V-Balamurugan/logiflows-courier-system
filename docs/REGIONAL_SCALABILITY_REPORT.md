# Regional Scalability Report — Prototype to Multi-District Expansion

## Executive Architecture Assessment

Phase 18.1 isolates operational activity to **Virudhunagar district** while proving zero structural lock-in:

1. **Zero Hardcoded Business Logic:** `ParcelService`, `ShipmentStateMachine`, `IntelligentPricingEngine`, `LedgerService`, `DispatchService` (GPFD), `RoutingEngine`, and `PlatformWorker` read regional scope dynamically via `RegionalActivationService.get_effective_policy(db)`.
2. **Verified Multi-District GeoJSON Loader:** Boundary checks load Polygon/MultiPolygon JSONs dynamically per active `GeoDistrict.code`. Adding Madurai, Thoothukudi, Tenkasi, or Tirunelveli requires only verified district GeoJSON files, `GeoDistrict` rows, and company/branch operational assignments.
3. **Measured Performance & Scalability:** Benchmarks executed via `backend/scripts/benchmark_phase18_1.py` verify sub-millisecond/low-millisecond point-in-polygon evaluation (with bounding-box preliminary rejection), fast regional overview queries, and linear database indexing across prototype (`150` parcels), single-district high-volume (`1,200` parcels), and multi-district (`Virudhunagar + Madurai`) configurations. Results are recorded in `artifacts/phase18_1_benchmark.json` and summarized in `docs/PHASE_18_1_VERIFICATION_REPORT.md`.
4. **Safe Operational Drain Controls:** Existing districts cannot be accidentally shut down while in-flight shipments remain open (`409 Conflict` in `strict` mode; `mode='drain'` halts new bookings gracefully while allowing active deliveries to conclude).

---

## Phase 18.2 Profiles A / B / C & Composite Index Optimization (`5e6f7a8b9c0d`)

Adding composite district indexes on `parcels` (`ix_parcels_sender_district_status_created` and `ix_parcels_sender_district_created` in `backend/alembic/versions/5e6f7a8b9c0d_phase18_2_parcel_district_index.py`) eliminated full-table scans and temp B-tree sorting in `benchmark_phase18_2.py`:

| Benchmark Profile | Volume / Scope | Before Index (`SCAN parcels`) | After Index (`USING INDEX`) | Speedup |
|---|---|---|---|---|
| **Profile A — Prototype** | `150` parcels (`1` district: Virudhunagar) | `2.854 ms` p50 (`10.241 ms` p95) | **`2.242 ms`** p50 (`6.651 ms` p95) | `1.27x` |
| **Profile B — District Growth** | `10,000` parcels (`1` district) | `16.032 ms` p50 (`21.896 ms` p95) | **`1.722 ms`** p50 (`5.921 ms` p95) | **`9.31x`** |
| **Profile C — Multi-District** | `25,000` parcels (`Virudhunagar + Madurai`) | `31.712 ms` p50 (`48.193 ms` p95) | **`1.726 ms`** p50 (`5.838 ms` p95) | **`18.37x`** |

- **2,185-Vertex OSM Virudhunagar Polygon PIP:** `1.044 ms` p50 / `1.703 ms` p95 (`200` evaluations).
- **Multi-District Serviceability Validation:** `3.523 ms` p50 / `7.61 ms` p95 (`100` evaluations).
- **Backup & Restore Integrity (`backend/scripts/verify_backup_restore.py`):** Verified SQLite online atomic snapshot & clean restore round-trip (`PRAGMA integrity_check = ok`, 100% row parity across operational & geographic tables).
