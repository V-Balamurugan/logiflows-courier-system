# LogiFlows — Shipday-Class Route Optimization & Real-Time Fleet Tracking Architecture
## Technical Design Document (India-Only Courier Operations)

**Date:** November 28, 2026  
**System:** LogiFlows Courier Management Platform  
**Target Capabilities:** Shipday Route Planning Parity adapted for Indian Logistics Corridors

---

## 1. Architectural Audit & Gap Analysis

An audit of the current LogiFlows repository revealed solid foundation components:
- **Routing Engine (`services/routing/`):** Providers (`local` with 2-opt heuristic, `osrm`, `ors`, `ortools` with pickup-and-delivery precedence, time windows, and capacity constraints).
- **Routes API (`routers/routes.py`):** Route previews, CRUD, dispatch, start, stop updates, re-optimization, and driver telemetry ingest.
- **In-Memory Broadcasters (`services/broadcaster.py`):** Milestone and route event pub/sub.
- **Frontend Workbench (`RoutesPage.tsx`, `LeafletMap.tsx`, `PublicTrackingPage.tsx`):** Stop lists, map markers, polyline geometries, and tracking.

### Identified Functional & Technical Gaps:
1. **Unconsumed Route Stream:** `/routes/{id}/events` SSE stream was not subscribed in the frontend; route status changes required manual refresh.
2. **Missing Driver-Facing Telemetry Pipeline:** No driver mobile interface existed to capture and stream live GPS pings (`navigator.geolocation.watchPosition`) into `/telemetry`.
3. **No Centralized Fleet Live Map:** Dispatchers lacked a real-time command screen (`/live`) showing all drivers, vehicles, active route polylines, stops, and late/off-route alerts on a unified map.
4. **Lack of Multi-Vehicle Auto-Assignment & Stop Import:** Dispatchers had to manually build routes rather than auto-assigning batches of consignments to available drivers and vehicles via multi-vehicle VRP, or uploading Excel/CSV stop manifests.
5. **Missing Proof of Delivery (POD):** No digital signature pad, camera photo capture, receiver OTP verification, or tamper-proof POD audit modal existed.
6. **In-Memory Broadcaster Scaling Bottleneck:** `RouteEventBroadcaster` and `MilestoneBroadcaster` were in-process only, breaking horizontal scaling across multiple Gunicorn/Uvicorn workers.

---

## 2. Real-Time Architecture & Redis Pub/Sub

```
+-----------------------------------------------------------------------------------+
|                                Client Applications                                |
|  - Dispatcher Fleet Live Map (/live)                                              |
|  - Route Planning Workbench (/routes)                                             |
|  - Mobile Driver Mode PWA (/driver) -> posts GPS pings every 5-10s                 |
|  - Customer Public Tracking (/tracking)                                           |
+-----------------------------------------------------------------------------------+
                                   |                 ^
                    HTTPS Telemetry|                 | Server-Sent Events (SSE)
                                   v                 |
+-----------------------------------------------------------------------------------+
|                                FastAPI Backend                                    |
|  - Rate-Limited Telemetry Ingest (1 ping / 3s, out-of-order check)                |
|  - Stream Token Generator (POST /routes/stream-token, 60s, single-use)             |
|  - Fleet Live Stream (GET /api/v1/routes/live/fleet)                              |
|  - Route Event Stream (GET /api/v1/routes/{id}/events)                            |
+-----------------------------------------------------------------------------------+
                   |                                       ^
                   v (Publish after DB commit)              | (Subscribe)
+-----------------------------------------------------------------------------------+
|                         Broadcaster Layer (Redis / Memory)                        |
|  - Redis Pub/Sub Channel: logiflows:events:fleet:{org_id}                         |
|  - Redis Pub/Sub Channel: logiflows:events:route:{route_id}                       |
|  - Automatic Fallback: Thread-safe In-Memory Async Queues when Redis unavailable   |
+-----------------------------------------------------------------------------------+
```

### Stream Token Authentication
Because standard browser `EventSource` cannot send custom `Authorization: Bearer <JWT>` headers, LogiFlows implements a cryptographically random, single-use, 60-second stream token:
- `POST /api/v1/routes/stream-token`: Returns `{ "stream_token": "<token>", "expires_in": 60 }`.
- `GET /api/v1/routes/live/fleet?token=<token>` or `GET /api/v1/routes/{id}/events?token=<token>`: Validates and invalidates the token upon connection, preventing bearer token leakage in server logs.

---

## 3. Data Model & Database Migrations

### New Tables:
1. `proof_of_delivery`:
   - `id`, `organization_id`, `parcel_id`, `route_stop_id`, `route_id`, `driver_id`
   - `recipient_name`, `signature_url`, `photo_url`, `notes`, `latitude`, `longitude`
   - `otp_verified`, `delivered_at`, `created_at`
2. `driver_locations`:
   - `id`, `organization_id`, `driver_id`, `route_id`, `latitude`, `longitude`
   - `speed_kmh`, `heading`, `accuracy_m`, `battery_pct`, `is_charging`, `recorded_at`, `created_at`
3. `route_alerts`:
   - `id`, `organization_id`, `route_id`, `driver_id`, `alert_type` (`LATE`, `OFF_ROUTE`, `STALE_GPS`, `FAILED_DELIVERY`)
   - `severity` (`INFO`, `WARNING`, `CRITICAL`), `message`, `metadata_json`, `is_resolved`, `resolved_at`, `created_at`
4. `notifications`:
   - `id`, `organization_id`, `recipient_phone`, `recipient_email`, `channel` (`SMS`, `WHATSAPP`, `EMAIL`)
   - `template_id`, `message_body`, `status` (`PENDING`, `SENT`, `FAILED`), `provider`, `error_message`, `sent_at`, `created_at`
5. `api_keys`:
   - `id`, `organization_id`, `key_prefix`, `hashed_key`, `name`, `is_active`, `expires_at`, `created_at`, `last_used_at`
6. `webhook_endpoints` & `webhook_deliveries`:
   - `url`, `secret`, `event_types`, `is_active`, HMAC-SHA256 signature, retry logs.

### Schema Extensions:
- `users`: `shift_start` (Time), `shift_end` (Time).
- `delivery_routes`: `planned_polyline` (Text), `optimization_summary` (JSON).
- `route_stops`: `priority` (`NORMAL`, `HIGH`, `VIP`, `FRAGILE`), `service_minutes` (Float).

---

## 4. Constraint Optimization Engine (OR-Tools Multi-Vehicle VRP)

- **Vehicle Presets (Indian Logistics):**
  - `BIKE`: Two-wheelers, 30 kg max payload, 28 km/h metro speed.
  - `VAN`: Tata Ace / Intra, 850 kg payload, 35 km/h metro speed.
  - `TRUCK`: ICV / 14-ft container, 3500 kg payload, 42 km/h corridor speed.
- **Constraints Modeled:**
  - Hard time windows (defaulting to 09:00 - 21:00 IST).
  - Stop priority penalty weights (VIP & FRAGILE visited earlier in sequence).
  - Vehicle cumulative weight capacity dimensions.
  - Driver work shift bounds (`shift_start` to `shift_end`).
  - Pickup-before-delivery precedence for multi-depot and transit consignments.
- **Auto-Assignment (`POST /routes/auto-assign`):**
  - Solves multi-vehicle routing over all unassigned consignments across available drivers and vehicles.
  - Emits one optimized `DeliveryRoute` per driver with clear explanation metrics.
- **Stop CSV / Excel Import (`POST /routes/import-stops`):**
  - Accepts CSV/XLSX with address, PIN code, time window, priority, and weight.
  - Validates 6-digit Indian PIN codes, geocodes with India bounding box bias (`countrycodes=in`), and flags low-confidence entries for dispatcher review.

---

## 5. Driver Mode PWA & Proof of Delivery (POD)

- **Mobile PWA (`/driver`):**
  - Large touch-optimized cards (minimum 44px targets).
  - Foreground GPS tracking (`watchPosition`, high accuracy, throttled to 5–10s intervals).
  - Offline resilient queue (stores pings and stop transitions when network drops and retries with exponential backoff).
  - Wake Lock API integration to prevent mobile screen sleep during navigation.
  - Deep links to native mapping apps (`Google Maps`, `Apple Maps`, `OpenStreetMap`).
- **Proof of Delivery Workflow:**
  1. Delivery OTP verification (optional per organization policy).
  2. Electronic Signature Canvas pad.
  3. Delivery photo capture (camera or file upload with client-side image compression $\le 5$ MB).
  4. Notes & GPS capture at point of handover.
  5. Cryptographic hash chaining to immutable custody ledger.

---

## 6. Real-Time Telemetry & Off-Route / Delay Monitoring

- **Delay Detection:** Emits `ROUTE_DELAYED` if current projected arrival at next stop exceeds scheduled time window by $\ge 15$ minutes.
- **Off-Route Detection:** Evaluates cross-track distance from driver's GPS coordinate to the planned route polyline. If distance $> 300$ meters for 2 consecutive pings, emits `OFF_ROUTE`.
- **Stale Telemetry:** If no GPS ping received for $> 120$ seconds while route is `IN_PROGRESS`, flags driver as `STALE_GPS`.
- **Dynamic ETA:** Recalculates remaining legs based on driver's live GPS coordinate, applying Indian metro time-of-day traffic congestion factors.

---

## 7. Security, Privacy & Indian Compliance

- **Tenant Isolation:** All endpoints, queries, and SSE streams enforce `organization_id` boundaries.
- **Zero-PII Public Tracking:** Public tracking shows driver first name, vehicle type, and live location relative to delivery stops, strictly suppressing personal phone numbers and customer details.
- **DPDP Act Compliance:** Location telemetry retention policy with automated archival after 72 hours.
