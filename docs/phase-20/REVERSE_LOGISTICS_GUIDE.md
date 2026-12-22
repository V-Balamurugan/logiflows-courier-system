# LogiFlows Smart Parcel System — Reverse Logistics Guide (NDR, RTO & Customer Returns)

---

## 1. Failed Delivery (NDR) & Rescheduling Flow

1. **Failed Delivery Log:** Agent logs a failure on `OUT_FOR_DELIVERY` -> parcel moves to `DELIVERY_FAILED` and enters `/api/v1/ndr/queue` (`ReturnsAndNdrPage.tsx`).
2. **Configurable Max Attempts Policy:** After reaching max failed attempts (or manager decision), `/ndr/parcels/{tn}/action` triggers `SCHEDULE_REATTEMPT`, `CORRECT_ADDRESS`, `REASSIGN_AGENT`, `HOLD_PARCEL`, or `INITIATE_RTO`.
3. **Customer Rescheduling:** Customers submit preferred dates & windows (`MORNING_09_12`, `AFTERNOON_12_16`, `EVENING_16_20`) via `/api/v1/reschedule`; branch managers approve/reject via `/api/v1/reschedule/{id}/review`, preventing reschedule loops once closed/delivered.

---

## 2. Failed-Delivery RTO vs Post-Delivery Customer Returns

| Workflow | Endpoint / Service | Parcel History Integrity |
|---|---|---|
| **RTO (`RTO_FAILED_DELIVERY`)** | `ReverseLogisticsService` / `/orchestration/parcels/{tn}/rto` / `/ndr/parcels/{tn}/action` (`INITIATE_RTO`) | Plans reverse `ShipmentJourney` from current hub back to origin branch/sender (`RETURN_TO_ORIGIN` -> `RETURNED_TO_SENDER`). |
| **Post-Delivery Return (`CUSTOMER_RETURN`)** | `POST /api/v1/returns` -> `POST /api/v1/returns/{code}/action` | Creates an independent `ReturnRequest` (`REQUESTED` -> `APPROVED` -> `PICKUP_ASSIGNED` -> `IN_TRANSIT` -> `RECEIVED_AT_ORIGIN` -> `HANDED_OVER_TO_SENDER`) **without erasing** the original forward `ProofOfDelivery` or forward `CustodyScan` chain. Duplicate active return requests return `HTTP 409`. |
