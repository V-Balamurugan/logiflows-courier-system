# Real-Time GPS Tracking & Navigation Architecture

## 1. Two Strictly Separated Modes
- **REAL GPS MODE:** Captures genuine driver coordinates using `navigator.geolocation.watchPosition()`, sends authenticated telemetry to `POST /api/v1/routes/{route_id}/telemetry`, updates dispatcher dashboards via SSE (`GET /api/v1/routes/live/fleet` and `GET /api/v1/routes/{route_id}/events`), and records raw/matched points in `driver_locations` (`is_simulated=false`, `telemetry_source=REAL_DEVICE_GPS`).
- **DEMO SIMULATION MODE:** Plays controlled trajectories along computed corridor geometries via `POST /api/v1/tn-companies/simulate-dispatch`, renders persistent `DEMO MODE (SIMULATED)` badges, never mutates production driver GPS state, and sets `is_live_gps=false`.

## 2. Driver Telemetry Ingestion & Safety Controls
- **Identity & Auth:** Driver identity is derived exclusively from the verified JWT session (`current_user`), scoped to the tenant/branch and assigned route (`DeliveryRoute.driver_id`).
- **Rate Limits & Ordering:** Rejects out-of-order timestamps (`< last_telemetry_at`) with HTTP `422` and enforces `>= 1.0s` spacing (client throttled at `>= 2.5s`) with HTTP `429`.
- **Poor GPS Accuracy Suppression:** Observations with coarse accuracy (`accuracy_m > 120m`) are suppressed from triggering off-route deviation counters.
- **GPS Map Matching:** `OSRMAdapter.match_gps_trace()` snaps GPS traces onto road geometry via OSRM `/match/v1/driving/` while keeping raw coordinates intact so true route deviations are never hidden.

## 3. Google Maps–Style Live Navigation & Browser Limitations
- Displays top maneuver card (`depart`, `turn`, `roundabout`, `fork`, `uturn`, `arrive`) parsed directly from OSRM `steps=true`, optional debounced `SpeechSynthesis` voice guidance, smooth marker animation between observations, accuracy radius ring, and pause-on-drag Vehicle Follow controls.
- **Mobile Browser Limitations:** Browser `watchPosition()` pauses when the tab is backgrounded, the screen locks, the OS suspends browser execution, or location permissions are denied/revoked. Both `DriverModePage` and Live Navigation explicitly surface permission/offline warnings and document this behavior.
