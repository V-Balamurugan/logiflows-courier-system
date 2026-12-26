# Tamil Nadu Logistics Company Dataset Integration

LogiFlows Phase 15 integrates the **Tamil Nadu Logistics GPS dataset** (`Tamil_Nadu_Logistics_GPS_Demo.csv`, **2,238 company records**) directly into PostgreSQL/SQLite as structured master reference data anchored via Corporate Identification Number (`cin`).

---

## 1. Master Data Schema (`logistics_companies`)

Defined in `backend/app/models/logistics_company.py` and managed by `backend/app/services/tamil_nadu_company_service.py`:

| Column | Type / Values | Purpose |
|---|---|---|
| `id` | Integer PK | Internal row identifier |
| `cin` | String(32), unique | Official Corporate Identification Number (anchoring key) |
| `company_name` | String | Registered legal entity name |
| `service_category` | String | Service classification (`Courier` prioritized first in sorting) |
| `registered_address`, `demo_city`, `district`, `state`, `pincode` | Strings | Registered Tamil Nadu address metadata |
| `latitude`, `longitude` | Float | Coordinate pair constrained within Tamil Nadu geographic bounds |
| `coordinate_source` | String | `EXACT_ADDRESS`, `PINCODE_CENTROID`, `CITY_CENTROID`, or `FALLBACK_LOCATION` |
| `coordinate_confidence` | Float | Numerical accuracy score `[0.0, 1.0]` |
| `verification_status` | String | Coordinate quality classification (`VERIFIED`, `APPROXIMATE`, `UNVERIFIED`) |
| `is_demo_coordinates` | Boolean | Flags approximate PIN/city coordinates (`Demo GPS Location` badge in UI) |
| `is_fallback_location` | Boolean | Marks coarse regional fallback centroids |
| `source_type` | String | Default `'IMPORTED_DATASET'` |
| `source_reference` | String | Traceability identifier pointing to the source CSV package |

---

## 2. Three-Way Data Provenance Separation

LogiFlows enforces strict boundaries between three data classes across `logistics_companies`, `organizations`, `branches`, `users`, `vehicles`, and `parcels` (migration `9a1b2c3d4e5f`):

1. **Imported Master Reference Data (`is_demo = False`, `source_type = 'IMPORTED_DATASET'`)**
   - The 2,238 imported Tamil Nadu company rows in `logistics_companies`.
   - Never overwritten or inflated by demo seeders (preserved at `2,238` rows).
2. **Verified Operational Data (`is_demo = False`, `source_type = 'OPERATIONAL'`)**
   - Production or operator-created organizations, branches, hubs, employees, vehicles, and consignments.
   - Untouched by `seed-demo` and `seed-demo-tn` resets.
3. **Demonstration Operational Data (`is_demo = True`, `source_type = 'COMPANY_MASTER_DEMO' | 'DEMONSTRATION'`)**
   - Deterministic Tamil Nadu demo networks (`TN-DEMO-01..04`, `[DEMO HUB]`, `[DEMO BRANCH]`, `TNDEMO...`, `LF-TN-DEMO-...`, `RTE-TN-DEMO-001`) visibly badged in the UI as **DEMO**.

---

## 3. Anchoring Organizations Without Breaking Tenant Isolation

- Operational tenants remain keyed by `Organization.id` (`organization_id`) across every table for fast integer joins and strict multi-tenant isolation (`ADR-001`).
- `Organization.company_cin` adds a nullable foreign key (`FK -> logistics_companies.cin`, `use_alter=True`) linking any courier company tenant to its official dataset entry (`Organization.logistics_company` relationship).
- All existing tenant queries, JWT claims, and HTTP `404` anti-leakage protections continue operating unchanged.

---

## 4. Coordinate Accuracy & Routing Exclusions

- Entries with `is_demo_coordinates = True` render an explicit **`Demo GPS Location`** indicator in `LogisticsCompaniesPage.tsx`, `TamilNaduMap.tsx`, and popups.
- Entries flagged `is_fallback_location = True` are excluded from address-exact route optimization and nearest-company lookup unless explicitly requested for simulation (`exclude_fallback=False`).
- Tamil Nadu bounding-box validation (`point_in_tamil_nadu`) restricts route planning, nearest-hub lookup, and branch onboarding to Tamil Nadu geography (`HTTP 422` otherwise).
