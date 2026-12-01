# Routing Provider Setup & Resilient Fallback Policy

## Supported Providers
Configured via `ROUTING_PROVIDER` in `backend/app/core/config.py`:
1. `osrm` / `auto`: Uses `OSRMAdapter` (`OSRM_BASE_URL`, default `https://router.project-osrm.org` or self-hosted OSRM instance) for `/route/v1/driving` (polylines, step-by-step maneuvers, `alternatives=true`) and `/table/v1/driving` (road ETA matrix).
2. `openrouteservice`: Uses `OpenRouteServiceAdapter` when `ORS_API_KEY` is configured (`ORS_BASE_URL`).
3. `local`: Offline deterministic Tamil Nadu corridor graph (Dijkstra/A* + 2-opt TSP + calibrated `DEFAULT_ROAD_TORTUOSITY = 1.30`).

## Circuit Breaker & Honest Provenance
- External HTTP calls pass through `CircuitBreaker` (`backend/app/services/routing/base.py`) and `_request_with_retry`.
- If OSRM or ORS times out, rate-limits, or returns 5xx, `RoutingEngine` and `compute_alternative_road_routes` degrade cleanly to the local corridor graph (`fallback_used=True`, `distance_basis='ROAD_ESTIMATE'`) with structured provenance logged on every response—never halting bookings or fabricating external road traffic.
