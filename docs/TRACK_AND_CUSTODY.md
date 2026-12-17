# Track & Custody Architecture

LogiFlows maintains an immutable, hash-chained chain-of-custody ledger across the parcel lifecycle (`backend/app/services/custody_service.py` & `backend/app/services/state_machine.py`).

---

## Supported Shipment Lifecycle
- **Standard / Hub Corridor:** `BOOKED -> PICKUP_SCHEDULED -> PICKED_UP -> AT_ORIGIN_BRANCH -> SORTED -> AT_ORIGIN_HUB -> IN_TRANSIT -> AT_DESTINATION_HUB -> AT_DESTINATION_BRANCH -> OUT_FOR_DELIVERY -> DELIVERED`.
- **Direct Local Delivery:** Supports direct `AT_ORIGIN_BRANCH -> OUT_FOR_DELIVERY -> DELIVERED` or `AT_ORIGIN_BRANCH -> IN_TRANSIT -> AT_DESTINATION_BRANCH` shortcuts when hub consolidation is unnecessary.
- **Exception & Return Workflows:** `PICKUP_FAILED` (reschedule/cancel), `DELIVERY_FAILED` (retry/return), `ON_HOLD`, `RETURN_TO_ORIGIN -> RETURN_IN_TRANSIT -> RETURNED_TO_SENDER`, `CANCELLED`.

---

## Atomic Custody Transfers (`POST /api/v1/custody/scan`)
1. Validates HMAC-SHA256 QR token (`LFQR.<tracking_number>.<issued>.<exp>.<nonce>.<sig>`).
2. Enforces multi-tenant isolation (`HTTP 404` on cross-company parcels) and duplicate `scan_reference` idempotency (`HTTP 409 Conflict`).
3. Transitions `Parcel` state atomically (`commit=False`) via `ShipmentStateMachine.transition`, updates `current_custodian_id`, `current_branch_id`, `current_vehicle_id`, appends `CustodyScan` (`previous_custodian_id`, `new_custodian_id`, `previous_location`, `new_location`, `employee_role`, `vehicle_id`, `evidence_reference`, SHA-256 `previous_hash` -> `record_hash`), and writes an `AuditLog` record in one transaction.
4. Broadcasts post-commit SSE milestone updates cleanly to authorized subscribers and sanitized public trackers.
5. `GET /api/v1/custody/{tracking_number}/verify-chain` recomputes every SHA-256 hash link and flags tampering (`tamper_detected=True`).
