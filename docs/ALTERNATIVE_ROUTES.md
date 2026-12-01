# Google Maps-Style Multi-Alternative Road Routes

## Engine (`backend/app/services/routing/alternatives.py`)
`compute_alternative_road_routes` generates up to **3 genuine road-network route options** (`POST /api/v1/routes/alternatives`):
1. **Primary OSRM Provider:** Queries `/route/v1/driving/{lng1},{lat1};{lng2},{lat2}?alternatives=true&steps=true&overview=full&geometries=geojson`.
2. **Diversity Deduplication:** Computes coordinate-overlap similarity (`_path_similarity_ratio`). Any candidate overlapping >= 88% (OSRM) or >= 82% (graph corridor) with an already selected option is dropped.
3. **Short-Hop Honesty Rule:** On short urban hops (< 12 km straight line) in local corridor mode, returns only **1 direct arterial path**—never inventing fake alternate geometry or fake traffic.
4. **Tamil Nadu Corridor Graph Fallback:** When external OSRM is unreachable, builds a weighted corridor graph across 21 major Tamil Nadu highway hubs and applies edge-penalty Dijkstra rerouting (`1.75x` penalty on used corridor edges) to discover distinct arterial alternatives.

## Map Styling & Telemetry (`TamilNaduMap.tsx`)
- Selected Route: Solid primary cobalt (`#2563EB`) with floating `XXm · YYkm` pill badge.
- Alternative Routes: Dashed slate (`#64748B`) clickable polylines with inline clickable ETA pills.
- Includes fuel burn estimation (`VEHICLE_MILEAGE_KMPL`) and INR cost calculation per option.
