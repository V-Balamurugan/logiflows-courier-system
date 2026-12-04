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
