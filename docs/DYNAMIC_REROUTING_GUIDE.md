# Dynamic Deviation Detection, Automatic Rerouting & Route Revisions

## 1. Noise-Tolerant Deviation Detection (`route_deviation_service.py`)
1. Every valid GPS observation is projected onto the planned route polyline (`point_to_polyline_metrics`) to measure cross-track distance in meters and distance travelled along the corridor.
2. Deviation threshold scales cleanly with GPS uncertainty and highway speed: `threshold_m = max(50.0, accuracy_m * 1.5 + speed_margin)`.
3. A route must record **3 consecutive** off-route observations (`consecutive_off_route_count >= 3`) while respecting a **25-second cooldown** (`last_reroute_at`) before triggering automatic rerouting. Single noisy GPS spikes do not trigger reroutes.

## 2. Automatic & Manual Rerouting
- **Trigger Paths:**
  - Automatic during `POST /api/v1/routes/{route_id}/telemetry` (`auto_reroute=true`)
  - Manual via `POST /api/v1/routes/{route_id}/reroute` (with optimistic `expected_version_id` concurrency protection)
- **Preservation Guarantees:**
  - Completed, failed, skipped, and locked (`is_locked=true`) stops remain untouched.
  - Recalculation starts from the driver's latest valid GPS location and re-routes remaining pending stops (`RoutingEngine.compute_route`, validating Tamil Nadu boundary compliance).
  - If external rerouting fails, the last valid route is preserved cleanly without inventing geometry.

## 3. Route Revisions & Deterministic ETA
- Every reroute creates an immutable `route_revisions` record storing `revision_number`, `previous_geometry`, `updated_geometry`, `recalculation_reason`, `trigger_source`, and before/after distance + ETA deltas.
- Broadcasts `ROUTE_REROUTED` via SSE to connected dispatchers.
- **Deterministic ETA (`GET /api/v1/routes/{route_id}/eta`):** Stores UTC timestamps (`original_eta_at`, `current_eta_at`, `eta_calculated_at`) and formats Asia/Kolkata (`IST`) display values alongside delay minutes and remaining distance. No speculative ML delay claims or fabricated live traffic lines are used.
