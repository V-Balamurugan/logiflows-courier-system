# LogiFlows Smart Parcel System — Route Optimization & Geospatial Guide

**Backend:** `backend/app/services/routing/` + `backend/app/services/geography_service.py` + `backend/app/services/gps_service.py`

---

## 1. Virudhunagar Polygon Serviceability

- Uses ray-casting (`point_in_district_boundary`) against OSM GeoJSON boundaries (`virudhunagar.geojson` — `2,185` vertices) rather than bounding boxes.
- Enforces active district containment (`ACTIVE_DISTRICTS=VIRUDHUNAGAR`) on booking, bulk CSV/XLSX imports, and road polyline vertices.

## 2. Graph & Vehicle Routing Engine

| Solver / Feature | Implementation | Notes |
|---|---|---|
| Inter-Hub Routing | `graph_solvers.py`: Dijkstra, Geodesic A*, Yen's K=3 Shortest Paths, Schedule-Aware Earliest Arrival | Selects same-hub bypass, direct hub, or multi-hop regional leg across the 8 Virudhunagar hubs. |
| Volumetric Batch Consolidation | `pack_volumetric_ffd` + `select_best_fit_vehicle` | First-Fit Decreasing packing across weight (kg) and volume (`cm³`) with vehicle capacity reservations. |
| Multi-Stop Delivery VRP | `ROUTING_PROVIDER=local` (default), `openrouteservice`, `osrm` + OR-Tools when `python_version < 3.14` | Level-1 greedy route insertion detour evaluator + driver self-optimization (`POST /routes/{id}/driver-optimize`). Falls back cleanly to pure-Python Haversine/nearest-neighbor + 2-opt when external OSRM/ORS or OR-Tools is unavailable. |
