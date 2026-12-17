# Phase 19 — Firebase Realtime Database GPS Tracking Guide

## 1. End-to-End Architecture

1. Assigned driver (or authorized dispatch staff) opens an active route session via `POST /api/v1/tracking/live-session/start` (PostgreSQL writes `FirebaseTrackingSession` and syncs `/tracking_acl/{session_key}` + `/active_tracking/{org_id}/{session_key}` to Firebase RTDB).
2. During active navigation, pings post to `/api/v1/routes/{route_id}/telemetry` every configurable interval (`GPS_UPDATE_INTERVAL_SECONDS=30`), validating WGS84 bounds and district/route ownership before writing `DriverLocation` in PostgreSQL and syncing coordinates to RTDB.
3. Customer or authorized tenant staff fetches the sanitized path from `GET /api/v1/tracking/live-session/{tracking_number}` and subscribes cleanly via `frontend/src/services/liveLocation.ts` (`subscribeAuthorizedLiveSession`), falling back to SSE `/api/v1/tracking/live/{tracking_number}` when RTDB is disabled.
4. When the route reaches `COMPLETED`/`CANCELLED` or `POST /api/v1/tracking/live-session/{route_id}/end` is called, PostgreSQL updates `status` and deletes `/tracking_acl/{session_key}` in RTDB so live subscriptions terminate immediately.

## 2. Security, Privacy & Simulation Rules

- **Strict RTDB Rules (`firebase/database.rules.json`):** Deny root `.read`/`.write`; deny client reads of `/tracking_acl`; permit session reads/writes strictly when `auth != null`, `tracking_acl/$session_key/readers|writers/$uid === true`, `status === 'ACTIVE'`, and `expires_at_ms > now`.
- **Simulated Mode Segregation:** Production rejects `is_simulated=true` (`SIMULATED_GPS_ALLOWED=false`). Demo UI displays `SIMULATED GPS DATA` explicitly.
- **Mobile Browser Limitation:** Web browsers suspend background `navigator.geolocation.watchPosition` when minimized or screen-locked; continuous background tracking on locked devices would require a native mobile wrapper.
