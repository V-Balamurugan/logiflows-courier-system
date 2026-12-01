# Last-Mile Delivery & Proof of Delivery (POD) Workflow

## Automated Last-Mile Allocation
- Endpoint: `POST /api/v1/assignments/auto-assign-delivery/{parcel_id}` (`JourneyService.auto_assign_last_mile`).
- Queries `PickupAssignmentService.find_nearby_agents` anchored around the destination branch and consignee drop pin, respecting vehicle weight capacity (`max_weight_kg >= parcel.weight_kg`) and active task headroom (`active_task_count < max_concurrent_tasks`).
- Creates `DeliveryAssignment(assignment_type='LAST_MILE', status='IN_PROGRESS')`, activates leg `LAST_MILE_TO_RECEIVER`, and logs `CustodyScan(OUT_FOR_DELIVERY)`.

## Final Completion & Failed Attempt Logging
- `POST /api/v1/deliveries/{parcel_id}/complete` (`JourneyService.record_delivery_outcome(..., delivered=True)`):
  - Checks agent proximity (`<= 120m` geofence unless dispatcher override).
  - Persists `DeliveryAttempt(status='DELIVERED')` and `GeofenceEvent(event_type='DELIVERED_AT_RECEIVER')`.
  - Records cryptographic `CustodyScan(DELIVERY_CONFIRMATION -> DELIVERED)`, closes `ShipmentJourney.journey_status = 'COMPLETED'`, and decrements `AgentPresence.active_task_count`.
- `POST /api/v1/deliveries/{parcel_id}/fail` (`delivered=False`):
  - Persists `DeliveryAttempt(status='FAILED', failure_reason=...)`, transitions parcel to `DELIVERY_FAILED` via `ShipmentStateMachine`, and releases the delivery agent's task slot for rescheduling.
