# LogiFlows Database Architecture

**Latest Alembic Revision:** `9b2c3d4e5f7a` (`down_revision = '9a1b2c3d4e5f'`)  
**Databases:** PostgreSQL 16 (Production & CI migration verification) and SQLite WAL/StaticPool (Isolated unit & local E2E runs).

---

## Core Relational Hierarchy

```
LogisticsCompany (2,238 master TN records, PK id, unique cin)
  └── Organization (operational tenant, FK company_cin -> logistics_companies.cin, source_type, is_demo)
        ├── Branch (is_hub, hub_type, parent_hub_id -> Branch.id, manager_id, handling/sorting/storage/loading capacities)
        ├── User (organization_id, branch_id, employee_code, designation, department, availability_status, role, is_demo)
        ├── Vehicle (organization_id, branch_id, vehicle_code, vehicle_number, vehicle_type [11 classes], assigned_employee_id, current_load_kg, fuel_type, mileage_kmpl, current_latitude/longitude)
        ├── Parcel (tracking_number, version_id optimistic lock, current_custodian_id, current_branch_id, current_vehicle_id, parcel_category, priority)
        │     ├── TrackingHistory (append-only status milestones & coordinates)
        │     └── CustodyScan (append-only SHA-256 hash-chained scan events, scan_reference unique index, prev/new custodian & location, vehicle_id, evidence_reference)
        ├── LinehaulManifest & ConsolidationBag (bag_items, linehaul_manifest_items, transfer_discrepancies)
        ├── DeliveryRoute (version_id optimistic lock, uq_active_vehicle_route partial unique index)
        │     ├── RouteStop (uq_active_parcel_on_route, eta_minutes_from_start)
        │     ├── RouteRevision (dynamically persisted deviation reroutes)
        │     ├── DriverLocation & RouteAlert
        │     └── ProofOfDelivery (signature_url, photo_url, otp_verified)
        └── AuditLog (organization_id, actor_id, actor_role, action, resource_type, resource_id, details, created_at)
```

---

## Key Data Provenance & Integrity Rules
- **Master vs Operational vs Demo Separation:** `source_type` (`IMPORTED_DATASET`, `VERIFIED_OPERATIONAL`, `DEMONSTRATION`) and `is_demo` boolean isolate demonstration fixtures from real customer/operator data and preserve all `2,238` CSV rows on demo resets (`cleanup-tn-demo`).
- **Concurrency & Locking:** Optimistic `version_id` on `parcels` and `delivery_routes`; partial unique indexes prevent double active vehicle routes and overlapping assignments.
