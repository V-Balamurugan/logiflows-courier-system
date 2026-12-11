# Regional Activation & Expansion Guide

## Activating Additional Verified Districts

LogiFlows separates geographical data from active service policies so onboarding new districts (e.g., Madurai, Thoothukudi, Tenkasi, Tirunelveli) requires **zero changes** to the state machine, GPFD dispatch, routing optimizer, billing engine, or frontend views.

### Requirements Before Activation

1. Verified GeoJSON `Polygon` or `MultiPolygon` saved in `backend/data/district_boundaries/<district_code>.geojson` (or stored on `geo_districts.boundary_geojson`) using `EPSG:4326`.
2. Operational company authorization (`OrganizationServiceRegion`) and active branches (`Branch`) inside that district polygon.
3. Decision on cross-district movement (`allow_inter_district_shipments = false | true`).

### Administrative API Workflow

- **Inspect Policy & Regions:** `GET /api/v1/regions/overview`
- **Activate Verified District (Super Admin):** `POST /api/v1/regions/districts/MADURAI/activate`
  - Rejects activation (`409 Conflict`) if the district lacks a verified polygon boundary.
  - Updates `geo_districts.is_operational = true`, adds code to `RegionActivationPolicy`, invalidates route cache prefixes (`route_alts:`), and logs `DISTRICT_ACTIVATED` to `AuditLog`.
- **Toggle Inter-District Policy:** `PATCH /api/v1/regions/policy` with `{ "allow_inter_district_shipments": true }`
- **Safe Deactivation / Drain:** `POST /api/v1/regions/districts/MADURAI/deactivate`
  - `mode: "strict"` (default): Rejects deactivation (`409 Conflict`) whenever active non-terminal shipments exist in that district.
  - `mode: "drain"`: Places district into `DRAINING` status (`is_operational = false`, `allow_pickup = false`), stopping new bookings while letting active deliveries finish cleanly.
