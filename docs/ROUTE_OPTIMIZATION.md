# Tamil Nadu Dynamic Route Optimization Guide

LogiFlows restricts operational road optimization to Tamil Nadu (`point_in_tamil_nadu` polygon check + GeoJSON exterior mask in `TamilNaduMap.tsx`).

---

## Algorithms & Providers Implemented
1. **Road Routing Providers (`routing/osrm.py`, `routing/ors.py`):** OSRM `route` (`steps=true`, `alternatives=true`), `table` distance/duration matrices, `match` snapping, and OpenRouteService adapter with stateful `CircuitBreaker` graceful degradation.
2. **Weighted Graph Shortest Paths (`routing/graph_solvers.py`):**
   - **Dijkstra** (`dijkstra_shortest_path`): Exact lowest distance or fastest duration shortest path over Tamil Nadu corridor graphs.
   - **A\*** (`astar_shortest_path`): Admissible Haversine heuristic search exploring $\le$ Dijkstra nodes.
3. **TSP & Vehicle Routing (`routing/local.py`, `routing/ortools_optimizer.py`):**
   - Nearest-Neighbor + bounded 2-Opt TSP refinement (`1.30x` tortuosity factor calibrated speeds across all 11 `VehicleType` classes).
   - Google OR-Tools CVRP / VRPTW / pickup-before-delivery solver with 3-second time budget.
4. **Multi-Vehicle Dispatch (`plan_multi_vehicle_dispatch`):**
   - Capacitated bin packing returning vehicle utilization metrics, fuel liters saved (`fuel_saved_liters`), INR savings (`cost_saved_inr`), and explicit `unassigned_parcels` reason codes (`OUTSIDE_TAMIL_NADU`, `EXCEEDS_MAX_VEHICLE_PAYLOAD`, `NO_AVAILABLE_VEHICLE_CAPACITY`).
