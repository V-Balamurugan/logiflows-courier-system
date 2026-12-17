# Real-Time GPS Tracking & Simulation Guide

LogiFlows separates **Authorized Live Driver GPS Telemetry** from clearly labeled **Simulated Route Playback** (`/live-tracking`, `DriverModePage.tsx`).

---

## Authorized Telemetry (`POST /api/v1/routes/{id}/telemetry`)
- Validates driver ownership / manager role, GPS bounds, timestamp freshness (15-minute window), coordinate plausibility, and active route state.
- Persists `DriverLocation` breadcrumbs, updates vehicle coordinates, and broadcasts updates via authenticated SSE (`/api/v1/routes/{id}/events` and `/api/v1/routes/live/fleet`).
- Detects sustained off-route deviation (`route_deviation_service.py`: accuracy gate + 3 consecutive hits beyond `OFF_ROUTE_THRESHOLD_METERS` + `25s` cooldown) and persists versioned `RouteRevision` recalculations.

## Simulated Playback Mode
- Triggered explicitly via the **"Switch to Demo Mode"** action (`SIMULATED_ROUTE_PLAYBACK` / `is_live_gps: false`) or via CLI:
  ```powershell
  cd backend
  .\venv\Scripts\python.exe -m app.cli simulate-drivers --routes 5 --steps 5 --delay 0.2
  ```
- Moves markers strictly along computed OSRM / corridor route geometry and never impersonates hardware GPS units.
- *Browser Limitation:* Background OS throttling pauses Web Geolocation in minimized browser tabs; continuous fleet tracking requires foreground tab focus or native device hardware telematic ingest.
