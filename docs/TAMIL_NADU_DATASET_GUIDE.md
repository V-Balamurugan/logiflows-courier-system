# Tamil Nadu Logistics Company Dataset & Coordinate Verification Guide

## 1. Dataset Source & Loading
- **Canonical File:** `backend/data/Tamil_Nadu_Logistics_GPS_Demo.csv`
- **Records:** `2,238` active Tamil Nadu logistics company records across `29` city clusters and `5` inferred categories (`Logistics`, `Shipping`, `Freight`, `Warehousing`, `Courier`).
- **Stable Identifier:** `cin` (Corporate Identification Number) with unique database index (`logistics_companies.cin`). CSV row indexes are never used as persistent keys.
- **Importer Commands:**
  - CLI: `python -m app.cli import-tn-companies` (idempotent upsert)
  - API: `POST /api/v1/tn-companies/import` (admin-protected)
  - Auto-seed: invoked by `init_db` when `logistics_companies` is empty.

## 2. Coordinate Provenance & Limitations
- All `2,238` source records carry `gps_is_synthetic=true`, `gps_accuracy=regional_demo_only`, and `location_verification=not_geocoded`.
- `2,216` rows use regional address/pincode centers (`registered_address_region_demo_center`, `pincode_prefix_demo_center`).
- `22` rows use `fallback_demo_hub_not_address_matched` with invalid `000000` PIN codes and are flagged `is_fallback_location=true`, `verification_status=UNVERIFIED`.
- **Policy:** Fallback records are **excluded by default** from address-based nearest search and corridor routing unless `allow_fallback_simulation=true` is explicitly selected for simulation.

## 3. Data Cleaning & Coordinate Verification Pipeline
1. **Validation:** Checks non-empty CIN/name, `Tamil Nadu` polygon membership (`point_in_tamil_nadu`), 6-digit Tamil Nadu PIN codes (`600xxx–643xxx`, marking `000000` invalid), and counts shared regional centroid clusters (`duplicate_coord_group_size`).
2. **Normalization:** Computes `normalized_address` via `normalize_address()` and resolves `district` across all 38 Tamil Nadu districts while preserving `registered_address`, `latitude`, and `longitude` immutably.
3. **Configurable Single-Record Geocoding:** `POST /api/v1/tn-companies/{cin}/geocode` resolves candidates into `resolved_latitude` / `resolved_longitude` with `verification_status = APPROXIMATE` (never bulk-hammering public demonstration endpoints and never auto-marking `VERIFIED`).
4. **Manual Operational Verification:** Authorized managers/admins (`POST /api/v1/companies/{cin}/verify-location` or `/tn-companies/{cin}/verify-location`) inspect the company record, move the map pin inside Tamil Nadu, optionally assign a separate warehouse `operational_label`, and mark `verification_status = VERIFIED`. Original CSV coordinates remain preserved.

## 4. Tamil Nadu Boundary & Map Restriction
- `backend/data/tamil_nadu_boundary.json` supplies a validated Tamil Nadu boundary polygon, exterior mask ring, and all 38 District HQ points (`GET /api/v1/geography/tamil-nadu-boundary`).
- Backend ray-casting (`point_in_tamil_nadu` and `validate_geometry_in_tamil_nadu`) rejects out-of-state coordinates and routes crossing outside Tamil Nadu when `strict_tamil_nadu=true`.
- Frontend `TamilNaduMap` renders the exterior state mask, locks Leaflet `maxBounds`, clusters shared hubs with `leaflet.markercluster` (zero fake jitter), and provides Zoom/Reset/Fullscreen/My Location/Fit Route/38-District overlay controls.
