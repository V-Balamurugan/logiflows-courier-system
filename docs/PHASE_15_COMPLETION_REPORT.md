# LogiFlows Phase 15 Completion Report

**Development Branch:** `feature/tamil-nadu-logistics-rebuild`  
**Backup Snapshot Branch:** `backup/pre-tn-rebuild` @ `3cc0d72` (`artifacts/backups/logiflows_pre_rebuild.db`)  
**Scope Completed:** Phase 11–12 Core Workflows -> Phase 13 Track & Custody Hardening -> Phase 14 Linehaul Transfers -> Phase 15 Tamil Nadu Dataset Integration, Company Architecture, Configurable Provisioning & Route Optimization. *(Phase 16+ deliberately NOT started until Phase 15 acceptance verified.)*

---

## Delivered Capabilities Summary

1. **Tamil Nadu Dataset (`2,238` Master Companies):**
   - Idempotent CSV import, dry-run validator (`import-tn-companies --dry-run`), duplicate CIN prevention, TN GeoJSON boundary checks, and 6-digit PIN flags (`32` invalid PINs flagged without distorting row count).
2. **Track & Custody Hardening (`Phase 13`):**
   - Single-transaction `CustodyService.process_scan` (`ShipmentStateMachine.transition(..., commit=False)` + `CustodyScan` + `Parcel` active custody pointers + `AuditLog` committed atomically).
   - Duplicate `scan_reference` idempotency guard (`HTTP 409 Conflict`).
   - Added sorting/hub/return states (`PICKUP_FAILED`, `SORTED`, `AT_ORIGIN_HUB`, `AT_DESTINATION_HUB`, `RETURN_IN_TRANSIT`, `RETURNED_TO_SENDER`) and `AuditLog` audit endpoint (`GET /api/v1/custody/audit-logs`), alongside PodService bugfix aligning state transitions cleanly.
3. **Configurable Provisioning & Credentials (`seed-tn`):**
   - Supports `small`, `standard` (`29` orgs across all `29` TN cities, `8` regional hubs, `29` branches, `219` `@logiflow.example` employee accounts with unique `secrets` passwords written only to `.gitignore`d `artifacts/private/demo_credentials.csv`, `148` `DEMO-TN-...` vehicles across 11 `VehicleType` classes, and `500` classified sample parcels), and `full` profiles plus `cleanup-tn-demo`.
   - Total seeded local DB totals verified: `2,238` CSV companies, `34` organizations, `11` hubs, `40` local branches, `240` user accounts, `166` vehicles, `509` parcels.
4. **Dynamic Route Optimization & Solvers (`Phase 15`):**
   - **Solvers:** Weighted corridor **Dijkstra** & admissible-heuristic **A\*** (`GET /api/v1/routes/corridor-shortest-path`), **Nearest Neighbor + 2-Opt**, **Google OR-Tools**, **OSRM / ORS** with circuit breakers, and capacitated **Multi-Vehicle Bin Packing** (`POST /api/v1/routes/multi-vehicle-plan`) returning `unassigned_parcels` reason codes and real `fuel_saved_liters` / `cost_saved_inr`.
   - Verified across all **12 intercity TN pairs**, **5 intracity clusters**, and a **100-parcel multi-vehicle capacity test**.

---

## Known Limitations & External Dependencies
- **OSRM Public API Dependency:** Live external routing depends on `OSRM_BASE_URL` network reachability; when offline or rate-limited, requests automatically degrade to calibrated `LocalHaversineOptimizer` (`1.30x` tortuosity) labeled explicitly as estimated (`fallback_used=True`).
- **Dataset GPS Accuracy:** CSV coordinates reflect regional city/PIN centers (`is_demo=True`), never verified physical door coordinates unless manually verified by an operator.
- **Browser Background GPS:** Browser Geolocation updates pause when mobile OS suspends background tabs; continuous tracking requires active foreground sessions or dedicated vehicle hardware units.
- **PostgreSQL CI Execution:** Local migration and Pytest runs verified against SQLite (`alembic upgrade/downgrade/check` + `169 passed`); remote GitHub Actions `backend-ci` runs authoritative PostgreSQL 16 verification when pushed.
