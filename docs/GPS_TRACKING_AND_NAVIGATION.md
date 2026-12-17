# GPS Tracking, Boundary Restraint & Live Navigation

## Tamil Nadu Boundary Validation
- GeoJSON boundary polygon & 38 district HQs reside in `backend/data/tamil_nadu_boundary.json`.
- `point_in_tamil_nadu(lat, lng)` (`backend/app/services/geography_service.py`) performs deterministic ray-casting validation on pickup pins, drop pins, and agent telemetry.

## Driver Telemetry & Geofence Monitoring
- Agent availability toggle: `POST /api/v1/agents/availability`
- Agent GPS ping stream: `POST /api/v1/agents/location` (`PickupAssignmentService.update_agent_location`)
- Every GPS update validates Tamil Nadu containment and checks distance to active targets (`<= 75m` logs `ARRIVED_AT_SENDER_GEOFENCE` or `ARRIVED_AT_ORIGIN_BRANCH_GEOFENCE` without forging premature custody transfer).

## Browser Location, Simulation & Honest Fallbacks
- `BookParcelPage.tsx` integrates browser `navigator.geolocation.getCurrentPosition`, draggable `P` / `D` pins on `TamilNaduMap.tsx`, and forward/reverse geocoding (`/locations/geocode`, `/locations/reverse-geocode`).
- `DriverModePage.tsx` displays clear browser geolocation permission/offline banners whenever browser GPS access is unavailable, alongside explicit simulated telemetry flags (`is_simulated`).
