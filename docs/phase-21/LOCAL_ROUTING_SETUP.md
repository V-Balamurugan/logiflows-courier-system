# LogiFlows Phase 21 — Local OSRM Routing & Map Tile Setup

## 1. Self-Hosted OSRM (`http://localhost:5000`)
- Backend setting `OSRM_BASE_URL` defaults to `http://localhost:5000` in native local mode (`backend/.env.local.example`) and `http://osrm:5000` inside Docker Compose (`docker-compose.virudhunagar.yml`).
- Prepare the Virudhunagar / Southern India `.osrm` MLD graph before enabling the `osrm` Compose profile:
  - Windows PowerShell: `.\deploy\osrm\prepare_virudhunagar_osrm.ps1`
  - Linux / macOS: `./deploy/osrm/prepare_virudhunagar_osrm.sh`
- Start OSRM container:
  ```powershell
  .\scripts\local-dev.ps1 up -WithOsrm
  ```

## 2. Routing Endpoints & Honest Traffic Metadata
- `OSRMAdapter` (`backend/app/services/routing/osrm.py`) supports:
  - `/route/v1/driving/` (geometry + turn-by-turn steps + alternatives)
  - `/trip/v1/driving/` (multi-stop sequencing)
  - `/table/v1/driving/` (distance & duration matrices)
  - `/match/v1/driving/` (GPS breadcrumb snap-to-road)
- `compute_alternative_road_routes()` explicitly sets `"traffic_available": false`, `"traffic_mode": "STATIC_POSTED_SPEEDS"`, and `"live_traffic_aware": false` per route—never fabricating fake real-time traffic jams.
- If OSRM is unreachable, `RoutingEngine` degrades cleanly via circuit breaker to `LocalHaversineOptimizer` (`TN_CORRIDOR_GRAPH` / 2-opt).

## 3. Configurable Frontend Map Tiles
- `frontend/src/config/mapTiles.ts` reads `VITE_MAP_TILE_URL` (default `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`) and `VITE_MAP_TILE_ATTRIBUTION`.
- All three Leaflet views (`LeafletMap.tsx`, `TamilNaduMap.tsx`, `FleetLiveMapPage.tsx`) attach `attachConfigurableTileLayer()`, which styles failed tile loads cleanly offline so route polylines, facility markers, and district masks remain functional without internet access.
