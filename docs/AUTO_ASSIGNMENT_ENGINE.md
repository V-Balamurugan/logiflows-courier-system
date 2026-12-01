# Auto-Assignment Engine (Rapido-Style Dispatch)

## Candidate Discovery & Ring Expansion
Implemented in `PickupAssignmentService.find_nearby_agents` (`backend/app/services/pickup_assignment_service.py`):
1. Filters agents belonging to the active `organization_id` with `is_online=True`, `is_available=True`, `active_task_count < max_concurrent_tasks`, fresh GPS telemetry, and vehicle capacity `max_weight_kg >= parcel.weight_kg`.
2. Expands search radius across concentric tiers: **2 km -> 5 km -> 10 km -> 20 km**.
3. Queries `OSRMAdapter.compute_distance_duration_matrix` (`/table/v1/driving`) when reachable, falling back cleanly to calibrated Haversine * `DEFAULT_ROAD_TORTUOSITY` road speed estimation.

## Scoring Weights (Normalized 0–100)
| Criterion | Weight | Computation |
| :--- | :--- | :--- |
| Pickup ETA | 50% | `1 - min(pickup_eta_min, 60) / 60` |
| Sender -> Origin Branch | 20% | `1 - min(sender_to_branch_min, 90) / 90` |
| Agent Workload | 15% | `1 - (active_task_count / max_concurrent_tasks)` |
| Payload Capacity Headroom | 10% | `(max_weight_kg - parcel_weight_kg) / max_weight_kg` |
| Reliability History | 5% | `AgentPresence.reliability_score` |

## Atomic Double-Accept Lock & Cascading Timeouts
- Offers have a **30-second countdown** (`expires_at`) by default (`POST /api/v1/pickups/{parcel_id}/dispatch`).
- `accept_offer` uses an atomic SQL `UPDATE assignment_offers SET status='ACCEPTED', version_id=version_id+1 WHERE id=:id AND status='OFFERED' AND version_id=:v` guarded by partial unique index `uq_active_offer_parcel_type (parcel_id, offer_type WHERE status='ACCEPTED')`. Competing accept attempts return **HTTP 409 Conflict**.
- Dedicated fleets (`auto_accept_dedicated=True`) auto-claim offers atomically.
- Declines (`/reject`) and stale expirations (`expire_stale_offers`) increment `attempt_count` and cascade to the next eligible ranked agent, escalating to `ESCALATED_TO_DISPATCHER` when exhausted (`/pickups/escalations`).
