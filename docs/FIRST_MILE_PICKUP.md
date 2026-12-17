# First-Mile Doorstep Pickup & Destination Auto-Switch

## End-to-End First-Mile Sequence
1. **Booking:** Customer or dispatcher sets pickup & drop pins on the interactive map (`BookParcelPage.tsx` -> `POST /api/v1/bookings`).
2. **Offer Dispatch & Privacy Masking:** Pending offers (`status='OFFERED'`) mask sender street address and phone (`Consignor (masked)`). Full sender identity and contact phone unlock only after atomic offer acceptance (`status='ACCEPTED'`).
3. **75m Arrival Geofence Guard:** `POST /api/v1/pickups/offers/{offer_id}/arrive` rejects arrival attempts further than `75.0` meters (`ARRIVAL_GEOFENCE_RADIUS_M`) with **HTTP 409 Conflict** unless an explicit supervisor `override_reason` is supplied. Verified arrivals persist an immutable `GeofenceEvent` without altering parcel custody prematurely.
4. **QR Verification & Automatic Destination Switch:** `POST /api/v1/pickups/offers/{offer_id}/verify-pickup` verifies signed `LFQR.*` or tracking code, executes `CustodyService.process_scan(PICKUP_VERIFICATION -> PICKED_UP)`, completes Leg 1 (`PICKUP_TO_SENDER`), and **automatically switches navigation** to Leg 2 (`PICKUP_TO_BRANCH`) with fresh multi-alternative road routes to the Origin Branch.
5. **Branch Intake Handover & Capacity Release:** `POST /api/v1/pickups/offers/{offer_id}/handover-branch` executes `ORIGIN_INWARD` (`AT_ORIGIN_BRANCH`), completes Leg 2, marks the pickup assignment `COMPLETED`, and decrements `AgentPresence.active_task_count` to free the agent for the next nearby pickup.
