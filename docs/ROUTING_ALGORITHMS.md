# Routing Algorithms, Provider Semantics & Solver Benchmarks

## 1. Consolidating Into One Pipeline
All corridor calculations and multi-stop optimizations share the unified pipeline across `RoutingEngine` (`backend/app/services/routing/`), `tamil_nadu_company_service.py`, and `RouteService`.

## 2. Implemented Algorithms
| Component | Role | Technical Behavior & Honesty Scope |
| :--- | :--- | :--- |
| **OSRM `/route/v1/driving`** | Point-to-point & fixed-stop road geometry, turn-by-turn steps, alternatives | Uses OpenStreetMap road topology with `steps=true&alternatives=true`. Normal OSRM CH profile optimizes duration (`FASTEST`); `SHORTEST_DISTANCE` selects the minimum-distance candidate among returned OSRM alternatives without falsely claiming global shortest-path CH guarantee. |
| **OSRM `/table/v1/driving`** | Asymmetric road distance & duration matrix (up to 25 stops) | Provides real road cost matrices (`OSRM_TABLE`), falling back cleanly to road-tortuosity estimates (`1.30x` Haversine) when unreachable. |
| **OSRM `/match/v1/driving`** | GPS trace map matching | Snaps recent breadcrumb traces (`tidy=true`) without discarding raw coordinates. |
| **Haversine Distance** | Nearest-company lookup, off-route metrics, geographic bounds | Great-circle geodesic distance (`6371 km` Earth radius); never presented as true road distance. |
| **Nearest Neighbor + 2-Opt** | Unconstrained multi-stop TSP / fixed-endpoint waypoint ordering | Evaluates asymmetric road distance/duration matrices to eliminate crossing legs cleanly in milliseconds. |
| **Google OR-Tools VRP** | Constrained pickup-delivery precedence, capacities, time windows | Activated for multi-stop/multi-vehicle fleet allocation with bounded wall-clock limit and clean fallback on Python 3.14 environments when native wheel unavailable (`ortools>=9.8.0; python_version < '3.14'`). |

## 3. Verified Benchmark Reference (`benchmark_solvers.py`)
Verified solver latency and distance trade-offs in Chennai corridor fixtures (`docs/ROUTE_OPTIMIZATION_GUIDE.md` ADR-014):
- `10` stops basic TSP: 2-Opt `18.5 ms` vs OR-Tools `3,102 ms` (identical `18.4 km`).
- `25` stops with pickup-delivery precedence: 2-Opt `64.2 ms` vs OR-Tools `3,150 ms` (OR-Tools `27.0%` shorter distance).
- `50` stops with precedence: OR-Tools achieves `51.7%` shorter distance under complex constraints.
