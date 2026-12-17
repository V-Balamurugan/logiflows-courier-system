# LogiFlows Repository Audit (`feature/tamil-nadu-logistics-rebuild`)

**Audit Date:** December 1, 2026  
**Audited Baseline Branch:** `phase-15/route-optimization-improvements` (head `3cc0d72`, plus uncommitted company-architecture upgrades & migration `9a1b2c3d4e5f`)  
**Backup Snapshot:** Branch `backup/pre-tn-rebuild` @ `3cc0d72`, SQLite backup `artifacts/backups/logiflows_pre_rebuild.db`  
**Track & Custody Reference Checkpoint:** Commit `fcd5155` (PR #5 `phase-13/tracking-custody`), building on `7e18a35` / `1afc5fb`.  
**Intermediate Phase 14 Checkpoint:** Commit `69e7cf2` (PR #6 `phase-14/linehaul-transfers`).  

---

## 1. Repository Technology Inventory

- **Backend:** Python 3.14 (local venv) / 3.12 (CI), FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic (`9a1b2c3d4e5f`), PyJWT, Bcrypt, ReportLab, QRCode, OR-Tools.
- **Database:** PostgreSQL 16 (production & CI migration/test check), SQLite WAL/StaticPool (local tests/dev).
- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, TanStack Query, Axios, Leaflet + MarkerCluster + OpenStreetMap tiles, Lucide React.
- **Automated Testing:** Pytest (165 tests pre-rebuild), Vitest + RTL (56 tests across 11 files), Playwright (20 E2E journeys x 3 viewports = 60 cases).

---

## 2. Dataset Inspection (`backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv`)

- **Total rows:** `2,238` unique company records (UTF-8 with BOM `\ufeffcin` header).
- **Geographic span:** `29` Tamil Nadu cities, `343` unique PIN codes.
- **Service categories (`service_category_inferred`):**
  - `Logistics`: `1,250`
  - `Shipping`: `523`
  - `Freight`: `314`
  - `Warehousing`: `114`
  - `Courier`: `37`
- **GPS Provenance:** Synthetic/regional coordinates flagged explicitly via `gps_is_synthetic` and `is_demo`; not verified branch street buildings.

---

## 3. Feature-by-Feature Classification

| Module / Phase | Classification | Observed Implementation State & Findings |
|---|---|---|
| **Auth & Security (`Phase 11–12`)** | Complete (verify RBAC extensions) | JWT login/refresh/logout, bcrypt hashing, `revoked_tokens` blacklist, rate limiting, `resolve_scoped_org_id` tenant isolation (`404` cross-tenant, `403` non-super-admin `X-Organization-Id`). |
| **TN Master Dataset (`Phase 15`)** | Complete (add CSV validator/CLI report) | `logistics_companies` table holds 2,238 records, searchable/paginated API (`/tn-companies`), `Demo GPS Location` labels, `is_fallback_location` guard. Needs explicit dry-run validator & import audit report command. |
| **Company / Org Provisioning** | Partial vs Rebuild Target | Current demo seeder provisions 4 demo orgs; rebuild requires **Small (5)**, **Standard (29 across all 29 TN cities)**, and **Full** configurable profiles plus 8 regional hubs. |
| **Branches & Hubs (`Phase 11–15`)** | Implemented (needs 8 TN regional hubs + capacity fields) | `Branch` supports `is_hub`, `hub_type`, `parent_hub_id`, `handling_capacity_kg`, TN polygon boundary check (`422`), `/branches/hubs`, `/branches/{id}/suggest-hub` (OSRM `/table`). Needs hub sorting/storage/loading metrics & 29-city coverage in Standard seed. |
| **Employees & Individual Credentials** | Partial vs Rebuild Target | Extended `employee_code`, `designation`, `department`, `availability_status` exist; however individual `logiflow.example` credential generation per employee (`artifacts/private/demo_credentials.csv`) and full role-based staffing structure are missing. |
| **Vehicles & Fleet (`Phase 12–15`)** | Partial vs Rebuild Target | Supports 7 types (`BIKE`..`TRUCK`), GPS fields, conflict-safe `/assign-driver` (`409`). Needs LCV, Medium Truck, Heavy Truck, Container Truck types, fuel/mileage estimates, and configurable per-branch/per-hub `DEMO-TN-...` fleet seeding. |
| **Track & Custody (`Phase 13 / PR #5`)** | Implemented — needs atomicity & audit enrichment | HMAC-SHA256 QR verification, SHA-256 hash-chaining (`verify-chain`), failed scan logging. **Finding:** `CustodyService.process_scan` invoked `ShipmentStateMachine.transition(..., commit=True)` prior to inserting `CustodyScan`; also lacks `previous_custodian_id`, `new_custodian_id`, `vehicle_id`, `scan_reference` duplicate guard, `SORTED`/`AT_ORIGIN_HUB`/`AT_DESTINATION_HUB`/`PICKUP_FAILED` states. |
| **Linehaul Transfers (`Phase 14 / PR #6`)** | Complete & Verified | Consolidation bags, linehaul manifests, CAS vehicle lock, inward reconciliation, transfer discrepancies. |
| **Proof of Delivery & Exceptions** | Implemented (verify frontend integration & return flow) | `ProofOfDelivery` model & `pod_service.py` exist; needs full return-to-sender lifecycle and UI confirmation wiring verification. |
| **Route Optimization (`Phase 15 / PR #7 & #8`)** | Partial vs Rebuild Spec | Has `OSRMAdapter` (`route`, `alternatives`, `steps`, `table`, `match`), `OpenRouteServiceAdapter`, `ORToolsRoutingOptimizer`, `LocalHaversineOptimizer` (NN + 2-Opt), `CircuitBreaker`, `GeocodingService`, `RouteDeviationService`, `TamilNaduMap`. **Missing from rebuild spec:** Explicit weighted graph **Dijkstra** & **A\*** solvers, fuel/cost saved summary, unassigned parcel infeasibility reporting across multi-vehicle dispatch, and 17 TN demo routes (12 intercity + 5 intracity) + 100-parcel multi-vehicle benchmark. |
| **Sample Parcels (`Standard Profile`)** | Partial | Only 8 demo TN parcels exist currently; target **Standard** profile requires **500** realistic classified sample parcels across Tamil Nadu scenarios via booking/state services. |
| **Frontend Workspaces** | Implemented — needs Audit Logs & multi-company/routing completeness | Light-blue UI, `CompanyContext`, `BranchHubsPage`, `BranchesPage`, `EmployeesPage`, `VehiclesPage`, `ParcelsPage`, `ShipmentLifecycle`, `RoutePlannerPage`, `LiveTrackingPage`, `RouteHistoryPage` present and passing Vitest; needs multi-vehicle dispatch & custody timeline enhancements verified E2E. |
