# Dynamic Rerouting & Off-Route Recovery

## Continuous Deviation Detection
Implemented in `PickupAssignmentService.update_agent_location` (`backend/app/services/pickup_assignment_service.py`) and `RouteService.ingest_driver_telemetry` (`backend/app/services/route_service.py`):
- **First-Mile & Leg Navigation (`ROUTE_DEVIATION_THRESHOLD_M = 50.0`):** Each incoming GPS ping measures distance from the current coordinate to the active `ShipmentLeg` selected route polyline.
- When off-route distance exceeds **50 meters**, `compute_alternative_road_routes` recomputes fresh alternatives from the agent's current live coordinate to the active leg's destination (`dest_lat`, `dest_lng`), preserving all previously completed legs and chain-of-custody records untouched.

## Dispatcher Alternative Override
- Dispatchers and agents can manually switch active corridors on any pending or in-progress leg via `POST /api/v1/journeys/{journey_id}/legs/{leg_id}/select-alternative`.
- The selected `alternative_id`, updated distance/duration metrics, actor ID, and override reason are appended to `ShipmentJourney.selected_route_summary_json` for complete operational auditability.
