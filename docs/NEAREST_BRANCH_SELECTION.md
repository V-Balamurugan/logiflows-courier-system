# Nearest Serviceable Branch Selection Engine

## Module & Endpoints
- Service: `ServiceAreaService.select_nearest_branch` (`backend/app/services/service_area_service.py`)
- Endpoints: `POST /api/v1/branches/nearest` and `GET /api/v1/branches/nearest`

## Selection Rules
1. **Tamil Nadu Boundary Guard:** Rejects coordinates outside Tamil Nadu polygon with **HTTP 422**.
2. **PIN Code Validation:** Enforces valid 6-digit Tamil Nadu PIN codes (`600xxx`–`643xxx`), rejecting `000000` and out-of-state PINs.
3. **District Serviceability Check:** Resolves sender district across all 38 districts (`service_areas`). If disabled (`is_serviceable=False`) without an active `fallback_hub_id`, raises **HTTP 409 Conflict** with `unavailable_reason`.
4. **Branch Feasibility Filter:** Evaluates all active organization branches (`is_active=True`, valid GPS):
   - Skips `INACTIVE` / `UNDER_MAINTENANCE` branches.
   - Skips branches whose active shipment queue meets capacity threshold.
   - Supports operating-hours checks against IST (`operating_hours`, e.g., `08:00-22:00`).
5. **Agent -> Sender -> Branch Minimization:** Computes combined travel time from nearest online agent -> sender pin -> branch plus light capacity load balancing, storing `selection_reason` and top `candidates` audit breakdown on `PickupRequest`.
