# LogiFlows Global Limited — End-to-End Automated Courier Lifecycle Specification

## 1. Architecture Overview

LogiFlows coordinates the complete courier lifecycle from customer booking to receiver-confirmed proof of delivery across all independent Tamil Nadu courier organizations on the platform while enforcing strict tenant/branch ownership boundaries, two-party physical handovers, durable database-backed GPFD auto-dispatch with a 15-minute (900s) escalation deadline, destination-based sorting & vehicle allocation, and keyed 6-digit OTP receiver confirmation.

```mermaid
flowchart LR
  Booking["Customer Booking & QR Generation"] --> GPFD1["Pickup GPFD Auto-Dispatch (1->2->3->5 km, 900s deadline)"]
  GPFD1 -->|Confirmed| PickupNav["Agent Next Action: Navigate & QR Pickup"]
  GPFD1 -->|900s Timeout| Esc["4-Tier In-App Escalation & Manual Override"]
  Esc --> PickupNav
  PickupNav -->|Confirm Pickup| BranchNav["Navigate to Origin Branch"]
  BranchNav -->|Two-Party Handover| OriginIn["Origin Branch Inward Receipt"]
  OriginIn --> Sort["Destination Sorting & Auto Manifest Vehicle Allocation"]
  Sort -->|Itemized QR Load Scan| Intercity["Intercity Linehaul & Live Telemetry"]
  Intercity -->|Dest Receiving| LastMileGPFD["Last-Mile GPFD (Anchored at Dest Branch, 900s)"]
  LastMileGPFD -->|Two-Party Collect Handover| OutDel["Out For Delivery & Receiver Navigation"]
  OutDel --> Confirm["Receiver Portal QR Token + 6-Digit OTP + Signature"]
  Confirm -->|Atomic POD| Delivered["DELIVERED & Closed Audit Trail"]
```

---

## 2. Configuration Flags (`backend/app/core/config.py`)

| Setting | Default | Description |
| :--- | :--- | :--- |
| `AUTO_DISPATCH_ENABLED` | `false` | Global feature flag (per-org policy overrides in `dispatch_policies`) |
| `DISPATCH_INITIAL_RADIUS_METERS` | `1000` | Initial GPFD pickup/last-mile radius |
| `DISPATCH_RADIUS_STEPS_METERS` | `1000,2000,3000,5000` | Progressive radius wave expansion |
| `DISPATCH_OFFER_TIMEOUT_SECONDS` | `15` | Bounded wave response collection window |
| `DISPATCH_MAX_DURATION_SECONDS` | `900` | 15-minute maximum dispatch deadline before escalation |
| `DISPATCH_OFFER_BATCH_SIZE` | `5` | Max offers emitted per wave |
| `DISPATCH_ETA_WEIGHT` / `WORKLOAD` / `IDLE` / `FAIRNESS` | `0.40 / 0.30 / 0.20 / 0.10` | Multi-objective GPFD agent scoring weights |
| `DELIVERY_OTP_EXPIRY_SECONDS` | `300` | Receiver 6-digit OTP expiry (5 minutes) |
| `DELIVERY_OTP_MAX_ATTEMPTS` | `5` | Invalid OTP lockout limit |
| `DELIVERY_OTP_RESEND_COOLDOWN_SECONDS` | `30` | Cooldown between receiver OTP resends |

---

## 3. Core Lifecycle Mechanisms

### A. 15-Minute Automatic Dispatch Deadline & 4-Tier Escalation (`DispatchService`)
1. On eligible booking, a durable `DispatchRequest` and `DispatchJob` are committed atomically.
2. Scheduled future bookings start the 900-second deadline clock on `activation_time` (`win_start - lead_minutes`), not booking creation time.
3. If no eligible candidate confirms within 900 seconds (or when all eligible candidates across all radius steps decline / are unavailable), `DispatchRequest` closes as `MANUAL_ASSIGNMENT_REQUIRED`, creates a deduplicated `OperationalException`, and sends persistent `IN_APP` notifications (`dedup_key`) to:
   - Responsible Origin/Destination Branch Manager
   - Responsible Branch Organization Admin
   - Courier / Booking Organization Admin
   - Platform Administrator (`SUPER_ADMIN`)
   - Customer (non-technical coordination update)

### B. Two-Party Physical Custody Handovers (`CustodyHandover` + `LifecycleService`)
- Pickup Agent initiates `PICKUP_TO_ORIGIN_BRANCH` (`POST /api/v1/lifecycle/handovers/initiate`).
- Receiving Branch Clerk/Manager acknowledges receipt via parcel QR scan (`POST /api/v1/lifecycle/handovers/{id}/confirm`).
- Backend strictly rejects self-confirmation (`initiated_by_id == current_user.id` → HTTP `403`).
- Last-Mile GPFD (`LAST_MILE`) automatically anchors search coordinates to **Destination Branch** (`dest_branch.latitude, dest_branch.longitude`) upon destination branch reconciliation (`AT_DESTINATION_BRANCH`). Parcel stays `AT_DESTINATION_BRANCH` until `BRANCH_TO_LAST_MILE_AGENT` QR handover completes (`OUT_FOR_DELIVERY`).

### C. Destination Sorting & Itemized Manifest Loading
- `GET /api/v1/lifecycle/sorting-queue`: Groups unassigned parcels at `AT_ORIGIN_BRANCH`/`SORTED` by destination branch.
- `POST /api/v1/lifecycle/linehaul/auto-allocate`: Capacity-aware Best-Fit Decreasing vehicle packing generating destination `LinehaulManifest` batches.
- `POST /api/v1/lifecycle/linehaul/manifests/{id}/verify-item-load`: Itemized per-parcel QR loading verification (`loaded_verified=True`). Scanning manifest header QR alone cannot mark items loaded.

### D. Receiver Delivery Confirmation Portal, Keyed OTP & Proof of Delivery
- Agent initiates confirmation (`POST /api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation`).
- Backend creates a high-entropy `DeliveryConfirmationSession.session_token`, issues a cryptographically random 6-digit OTP (`secrets.randbelow`), stores only its keyed `HMAC-SHA256` digest (`otp_hash`), and dispatches the OTP strictly to the receiver's registered contact (`DELIVERY_OTP` category is filtered from staff/agent notification endpoints).
- Receiver opens `/confirm-delivery/{token}`, verifies the 6-digit OTP (max 5 attempts, 300s expiry, 30s resend cooldown), draws handwritten acknowledgment signature on touchscreen/mouse/stylus canvas, and confirms receipt.
- `DeliveryConfirmationService.verify_and_complete_delivery` atomically records `ProofOfDelivery` (with SHA-256 `signature_hash`), appends a hash-chained `DELIVERY_CONFIRMATION` `CustodyScan`, transitions parcel to `DELIVERED`, completes active assignments/route stops/journey legs, releases agent workload slots, and blocks session replay (`HTTP 409`).

---

## Secure Pickup Confirmation, Automatic Next-Destination Selection & Live Delivery Navigation

1. **Staged Driver Execution Workflow (`DeliveryAssignment.workflow_stage`):**
   - `ASSIGNED` → `EN_ROUTE_TO_PICKUP` (`Start Navigation to Sender`) → `ARRIVED_AT_PICKUP` (`I Have Reached the Pickup Location`, proximity arrival only — never auto-collects) → `PICKUP_VERIFIED` (`Scan Parcel QR`, HMAC + tenant + assignment + custody + replay validation) → `READY_FOR_TRANSPORT` (`I Have Picked Up the Parcel` with explicit physical custody acknowledgment and `409 Conflict` duplicate rejection) → `IN_TRANSIT_TO_BRANCH` / `OUT_FOR_DELIVERY` (`Start Delivery to Branch` / `Start Delivery to Receiver`) → `ARRIVED_AT_BRANCH` / `ARRIVED_AT_RECEIVER` → `BRANCH_HANDOVER_PENDING` / `DELIVERY_VERIFICATION_PENDING` → `RECEIVED_AT_BRANCH` / `DELIVERED`.
2. **Automatic Next-Destination Selection Engine (`resolve_next_destination`):**
   - **Scenario A (Default — Branch-First Inbound):** Routes collected parcels to `Origin Branch` even when sender and receiver are in the same city.
   - **Scenario B (Strictly Policy-Gated Direct Delivery):** Routes directly to `Receiver Location` only when ALL safety gates pass (`DispatchPolicy.allow_direct_delivery`, `Parcel.direct_delivery_authorized`, eligible express/same-day/overnight service, valid Tamil Nadu coordinates, weight ≤ 25 kg, and vehicle/route eligibility).
   - **Scenario C (Last-Mile Delivery After Branch Dispatch):** Automatically sets next destination to `Receiver Location` for `BRANCH_TO_LAST_MILE_AGENT` assignments with `Start Delivery to Receiver`.
   - **Scenario D (Multi-Parcel Pickup Sequencing):** Recommends `NAVIGATE_TO_NEXT_PICKUP` when additional `ASSIGNED` pickup tasks remain, with `/api/v1/lifecycle/agents/me/optimize-pickups` re-sequencing remaining uncollected pickups by nearest road order.
3. **Embedded Google Maps-Style Live Navigation (`LiveNavigationPanel` + `LeafletMap`):**
   - Dark cockpit navigation HUD (`#030407` / `#1558C9` / `#D4FF24`), active road polyline and alternative route comparison (`20s` timeout / explicit `live_traffic_aware: False` honesty), turn-by-turn maneuver instructions, GPS accuracy/freshness monitoring, `Recenter Map` / `Follow Current Location` / `View Complete Route` viewport controls, `Retry Route Calculation`, and `Report Delivery Issue`.
   - Automatic off-route detection (`route_deviation_service.evaluate_deviation_and_maybe_reroute`) recalculates the active leg while preserving destination stops and completed stops, and retains valid previous geometry if OSRM fails.
4. **Database Migration:**
   - Schema additions delivered in Alembic revision `8b3c2d9e1a44_pickup_destination_navigation_workflow.py` (`revises: 7ad1ede79338`).
