# Automatic Dispatch Policy & Operating Modes — LogiFlows Global Limited

## Preserved Manual-First Default
- Global setting `LOGISTICS_WORKFLOW_MODE` defaults to **`manual`**.
- Company-level `dispatch_policies` (`backend/app/models/auto_dispatch.py`) preserve manual assignment out of the box (`auto_dispatch_enabled = false`, `workflow_mode_override = "manual"`).

## Configurable Per-Company Controls
Authorized `ORG_ADMIN` / `SUPER_ADMIN` operators may configure `dispatch_policies` per tenant (`GET/PUT /api/v1/dispatch/policy`):
- **`workflow_mode_override`**: `"manual"` (default), `"hybrid_auto"` (GPFD proximity wave + manual approval), or `"auto"` (where explicitly enabled).
- **`auto_pickup_enabled` / `auto_last_mile_enabled` / `auto_linehaul_enabled`**: Independent switches per stage.
- **Proximity & Offer SLA**: `initial_radius_meters`, `radius_steps_meters`, `max_radius_meters`, `offer_batch_size`, `offer_timeout_seconds` (e.g., `15s`), and **`escalation_timeout_seconds`** (`900s` persistent SLA deadline).
- **Operational Guardrails**: `operating_hours_start`, `operating_hours_end`, `escalation_notify_roles_json`, `customer_eta_visibility`, `linehaul_auto_recommend`, `notification_channels_json`.

## Concurrency & Invariants
- Concurrent offer acceptance uses PostgreSQL row locks (`SELECT ... FOR UPDATE`), unique active pickup assignment enforcement, and optimistic version checks. Among `2`, `5`, or `10` simultaneous agent acceptances, **at most 1 succeeds**.
- Unaccepted dispatch requests exceeding `escalation_timeout_seconds` persist across worker restarts and transition deterministically to `ESCALATED_MANUAL` + `OperationalException` for dispatcher takeover.
- Linehaul consolidation recommendations (`GET /api/v1/linehaul/recommendations`) are strictly advisory; loading and dispatch still require explicit manager/driver QR confirmation.
