# LogiFlows Smart Parcel System — End-to-End Courier Lifecycle Guide

## 1. Parcel State Machine

```mermaid
stateDiagram-v2
    [*] --> BOOKED
    BOOKED --> PICKUP_ASSIGNED: Manual Assign / GPFD Accept
    PICKUP_ASSIGNED --> PICKUP_IN_PROGRESS: Start Pickup Navigation
    PICKUP_IN_PROGRESS --> PICKED_UP: Pickup QR + Sender OTP Confirm
    PICKED_UP --> AT_ORIGIN_BRANCH: Two-Party Handover Confirm
    AT_ORIGIN_BRANCH --> SORTED: Origin Hash Sortation Scan
    SORTED --> IN_TRANSIT: Linehaul Manifest Dispatch
    IN_TRANSIT --> AT_DESTINATION_BRANCH: Arrival & Reconcile
    AT_DESTINATION_BRANCH --> OUT_FOR_DELIVERY: Last-Mile Assign / GPFD
    OUT_FOR_DELIVERY --> DELIVERED: Delivery QR + Receiver OTP + Signature
    OUT_FOR_DELIVERY --> DELIVERY_FAILED: Failed Delivery Attempt (NDR)
    DELIVERY_FAILED --> RESCHEDULED: Customer/Manager Reschedule
    RESCHEDULED --> OUT_FOR_DELIVERY: Reattempt Dispatch
    DELIVERY_FAILED --> RETURN_TO_ORIGIN: Max Attempts / Manager RTO
    RETURN_TO_ORIGIN --> RETURNED_TO_SENDER: RTO Reverse Delivery
    BOOKED --> CANCELLED: Pre-pickup Cancel
```

---

## 2. Operational Guards Enforced in Code

- **Manual-First Default (`LOGISTICS_WORKFLOW_MODE=manual`):** Newly booked parcels enter `PENDING_REVIEW` and await manager review (`POST /parcels/{tn}/review`) and explicit pickup/last-mile/linehaul assignment unless GPFD auto-dispatch is triggered or enabled.
- **No Unverified Collection or Delivery:** GPS proximity supports arrival telemetry (`confirm-pickup-arrival`, `confirm-receiver-arrival`), while physical state transitions require signed `LFQR.*` QR verification + OTP confirmation.
- **Two-Party Branch Handovers:** Origin/Destination handovers (`/lifecycle/handovers/*`) strictly enforce `initiated_by_id != current_user.id`.
- **Workforce & Vehicle Guards:** Employees on approved `EmployeeLeaveRequest` and vehicles with active `IN_PROGRESS` `VehicleMaintenanceRecord` or `VehicleStatus.MAINTENANCE` are excluded from manual & GPFD assignment.
