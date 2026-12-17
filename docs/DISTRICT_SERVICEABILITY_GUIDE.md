# District Serviceability Guide

## Point-in-Polygon Validation (No Bounding-Box Approximations)

LogiFlows evaluates every pickup pin, drop pin, branch coordinate, and serviceability check against actual `Polygon` and `MultiPolygon` boundaries (`backend/app/services/geography_service.py`):

- `_point_in_ring(lat, lng, ring)` implements deterministic ray-casting over GeoJSON coordinates.
- `point_in_geojson_geometry(...)` supports exterior polygons, interior exclusion holes, and MultiPolygons, using the rectangle bounding box strictly as a fast preliminary rejection pre-filter — never as the acceptance verdict.
- Postal PIN codes (`626xxx`) assist localization and pre-fill hints, never bypassing polygon containment checks (e.g., a border coordinate outside Virudhunagar is rejected even if a valid TN PIN is entered).

---

## Five-Layer Booking Serviceability Gate

When `RegionalActivationService` enforcement is active (`RegionActivationPolicy.enforcement_enabled == true` or `STRICT_DISTRICT_BOUNDARY_ENFORCEMENT == true`), `ParcelService.create_parcel` and `/api/v1/bookings` validate:

1. **Sender Coordinates** lie inside Tamil Nadu and inside an activated district polygon.
2. **Receiver Coordinates** lie inside Tamil Nadu and inside an activated district polygon.
3. **Origin & Destination Branches** are operational, active, and located inside activated districts.
4. **Inter-District Policy:** If `allow_inter_district_shipments == false`, sender and receiver must resolve to the same active district.
5. **Organization Coverage:** Checks `organization_service_regions` so a courier company deactivated for a district cannot accept bookings there.

Unserviceable requests return HTTP `422` (outside active polygon / inter-district blocked) or HTTP `409` (inactive org region / hub) with customer-friendly English & Tamil guidance.
