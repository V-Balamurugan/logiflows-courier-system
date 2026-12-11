# District Route Optimization & Full-Polyline Boundary Guide

## Full-Geometry Validation vs Endpoint-Only Checks

External routing engines (e.g., OSRM public server) may select a fast highway detour whose path momentarily exits Virudhunagar district boundary into neighboring districts (such as Madurai along NH44/NH38 corridors) even though both start and end stops lie inside Virudhunagar.

To prevent silent boundary violations without clipping coordinates or fabricating straight lines:

1. `compute_alternative_road_routes(...)` inspects **every vertex `[lat, lng]`** of each candidate road polyline via `validate_geometry_in_regions(geom, active_district_codes, db=db)`.
2. Each alternative reports:
   - `inside_active_region` (`true` / `false`)
   - `outside_vertex_count` (`int`)
   - `boundary_violations` (list of out-of-district vertices up to 10)
3. When multiple alternatives exist, routes with `inside_active_region == true` are automatically ranked and selected first (`is_selected = true`).
4. When every OSRM candidate crosses outside the active district, `boundary_violation_detected: true` and an explicit `boundary_note` are returned honestly so dispatchers/route planners can review or use the local Virudhunagar highway corridor graph (`VIRUDHUNAGAR_CORRIDOR_GRAPH` linking all 11 Virudhunagar towns inside the polygon).

## Region-Aware Cache Keys

Route alternatives computed via `POST /api/v1/routes/alternatives` use cache keys prefixed with active region scope (`route_alts:<ACTIVE_DISTRICTS>:<provider>:<vehicle>:<coords>`). Activating, deactivating, or updating regional policies invalidates the `route_alts:` cache prefix automatically.
