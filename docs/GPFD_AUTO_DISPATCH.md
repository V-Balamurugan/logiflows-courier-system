# LogiFlows Global Limited — GPFD Intelligent Auto-Dispatch Architecture & Operations Guide

## 1. Overview & Problem Solved

LogiFlows **Geospatial Proximity-Based Fair Dispatch (GPFD)** replaces naive first-click-wins broadcast races and arbitrary distance-only dispatch with a durable, bounded-wave, concurrency-safe automatic parcel pickup assignment engine scoped to Tamil Nadu operational boundaries (`7.5°–13.6° N`, `76.1°–80.4° E`).

When a customer books a pickup parcel (`POST /api/v1/parcels`) in an organization with GPFD enabled, the system records a durable `DispatchRequest` (`PENDING` / `SCHEDULED`) and enqueues an asynchronous `DispatchJob` inside the same database transaction—never blocking customer checkout and never creating premature assignments.

---

## 2. Database Schema & Migration (`4603feec9abf`)

Alembic revision `4603feec9abf` (`alembic upgrade head`) adds/extends:

| Table | Key Columns & Constraints |
|---|---|
| `delivery_assignments` | `assignment_source` (`MANUAL_ASSIGNMENT` \| `AUTO_DISPATCH`), `dispatch_request_id` FK (`dispatch_requests.id`), `version_id`; preserves `uq_active_parcel_assignment`. |
| `agent_presences` | `availability_state` (`OFFLINE`, `AVAILABLE`, `BUSY`, `ON_TRIP`, `ON_BREAK`, `UNAVAILABLE`), `shift_active`, `device_recorded_at`, `server_received_at`, `last_heartbeat_at`, `available_since_at`, `location_source`, `location_anomaly_flag`, `location_anomaly_reason`; composite index `ix_ap_org_avail_lat_lng`. |
| `dispatch_policies` | Per-organization or platform-default configuration (`auto_dispatch_enabled`, `initial_radius_meters`, `radius_steps_meters`, `max_radius_meters`, `offer_batch_size`, `offer_timeout_seconds`, `max_dispatch_duration_seconds`, `location_max_age_seconds`, `location_max_accuracy_meters`, `max_agent_workload`, `eta_weight`, `workload_weight`, `idle_weight`, `fairness_weight`, `allow_cross_branch`, `allow_cross_company`, `policy_version`). |
| `dispatch_requests` | Tracks parcel pickup dispatch lifecycle (`PENDING`, `SCHEDULED`, `SEARCHING`, `OFFERING`, `COLLECTING_RESPONSES`, `FINALIZING`, `ASSIGNED`, `RETRY_PENDING`, `MANUAL_ASSIGNMENT_REQUIRED`, `CANCELLED`, `FAILED`). Enforces partial unique indexes `uq_active_dispatch_request_parcel_stage` and `uq_dr_confirmed_assignment_id`. |
| `dispatch_offers` | Per-agent offer record per wave (`PENDING`, `ACCEPTED_PENDING_CONFIRMATION`, `SELECTED`, `NOT_SELECTED`, `DECLINED`, `EXPIRED`, `REVOKED`), storing straight-line/road distance, ETA source, normalized subscores, composite score, deterministic tie-breaker hash, and `uq_dispatch_offer_req_agent_wave`. |
| `agent_dispatch_statistics` | Rolling 24h `recent_available_working_seconds`, `recent_confirmed_assignments`, `recent_completed_assignments`, `available_waiting_seconds`, `last_confirmed_assignment_at`, `current_workload`. |
| `dispatch_jobs` | Durable PostgreSQL/SQLite job queue (`DISPATCH_WAVE`, `FINALIZE_WAVE`, `SCHEDULED_ACTIVATION`) with lease fields (`claimed_by`, `claimed_at`, `lease_expires_at`, `attempt_count`, `idempotency_key`). |
| `dispatch_outbox_events` | Post-commit SSE delivery outbox for real-time agent/customer/manager notifications. |

---

## 3. Geospatial Candidate Discovery & Multi-Criteria GPFD Scoring

### 3.1 Hard Eligibility Gates (`backend/app/services/gpfd/dispatch_service.py`)
Candidates are discovered via a spherical bounding-box prefilter (`ix_ap_org_avail_lat_lng`) followed by exact great-circle Haversine filtering (`<= radius_m`, expanding `1000 m → 2000 m → 3000 m → 5000 m`):
1. Explicit operational availability: `availability_state == 'AVAILABLE'`, `is_online == True`, `is_available == True`.
2. Tenant / partner isolation: same organization (or explicit active `PartnerAgreement` if `allow_cross_company=True`), and same branch unless `allow_cross_branch=True`.
3. Shift window & active duty validation.
4. GPS quality & Tamil Nadu bounds: inside TN operational bounds, age `<= location_max_age_seconds` (default `60s`), accuracy `<= location_max_accuracy_meters` (default `50 m`), and not flagged for teleportation (`> 220 km/h` implied speed jump).
5. Capacity & workload fit: `active_assignments < max_agent_workload`, active/assigned vehicle has capacity `max_weight_kg >= parcel.weight_kg` and zero active linehaul/delivery-route vehicle conflicts.

### 3.2 Road ETA Matrix & Honest Degraded Fallback
- Batch matrix queries use `OSRMAdapter.get_distance_duration_matrix` (`/table/v1/driving`) labeled `eta_source = "OSRM_TABLE"`.
- If external OSRM is unreachable, GPFD falls back to TN road tortuosity approximation (`eta_source = "PROXIMITY_DEGRADED"`, `is_degraded_estimate = True`) rather than failing silently.

### 3.3 Composite GPFD Formula (`backend/app/services/gpfd/scoring.py`)
Default weights (sum-validated & normalized to `1.0`):

$$\text{Score}_a = 0.40 \cdot S_{\text{ETA}} + 0.30 \cdot S_{\text{workload}} + 0.20 \cdot S_{\text{idle}} + 0.10 \cdot S_{\text{fairness}}$$

Where all components scale cleanly to $[0, 100]$:
- $S_{\text{ETA}} = 100 \times (1 - \min(\text{eta}_s, \text{cap}_s) / \text{cap}_s)$ (default cap `1800s`)
- $S_{\text{workload}}$ combines active parcel workload ratio (`75%`) and vehicle payload utilization (`25%`)
- $S_{\text{idle}}$ rewards verified waiting time since the last assignment (`idle_cap_seconds = 3600s`) accrued strictly while `AVAILABLE`
- $S_{\text{fairness}}$ penalizes recent availability-adjusted assignment concentration ($r_i = \text{confirmed}_i / \max(\text{avail\_hrs}_i, 1.0)$)

### 3.4 6-Level Deterministic Tie-Breaking
Ties within `0.0001` score points resolve deterministically using:
1. Lower `pickup_eta_seconds`
2. Fewer `active_assignments`
3. Longer `idle_seconds`
4. Older `last_confirmed_assignment_at`
5. Deterministic daily rotation key `SHA-256(dispatch_request_id : agent_user_id : UTC-date : policy_version)[:16]`
6. Lower `agent_user_id`

---

## 4. Concurrency, Offer Privacy, & State Finalization

1. **Bounded Wave & Pre-Confirmation PII Masking:** Up to `offer_batch_size` (default `5`) candidates receive simultaneous time-bounded `PENDING` offers (`15s` default). Before confirmation (`SELECTED`), `sender_name`, `sender_phone`, and street address are masked to neighborhood/city/PIN (`Near Egmore, Chennai (600008)`).
2. **No First-Click-Wins Race:** `POST /api/v1/dispatch/offers/{id}/accept` transitions only that agent's offer to `ACCEPTED_PENDING_CONFIRMATION` (`"Acceptance received. Waiting for assignment confirmation."`)—never creating a `DeliveryAssignment` directly. Declines (`POST .../decline`) record optional reason neutrally with zero fairness penalty.
3. **Atomic Wave Finalization:** `DispatchService.finalize_dispatch_wave` acquires row locks (`SELECT ... FOR UPDATE` on PostgreSQL) on `DispatchRequest` and `Parcel`, evaluates all `ACCEPTED_PENDING_CONFIRMATION` offers via live GPFD scoring, and revalidates eligibility inside a nested savepoint around shared `AssignmentService.assign_parcel_internal(..., assignment_source="AUTO_DISPATCH")` (enforcing consistent lock order `Parcel → User → Vehicle`). Losing candidates transition atomically to `NOT_SELECTED`.
4. **Clean SSE Connection Lifecycle:** `GET /api/v1/agents/me/stream` verifies short-lived stream tokens (`st_...`) or JWTs using an ephemeral DB session closed *before* opening `StreamingResponse`, avoiding SQLAlchemy connection-pool exhaustion under long-lived browser connections.

---

## 5. Benchmark Comparison (`python -m app.cli benchmark-gpfd`)

Deterministic 40-request / 12-agent synthetic Tamil Nadu benchmark comparing 4 baselines against GPFD (`0.40 ETA / 0.30 Workload / 0.20 Idle / 0.10 Fairness`):

| Strategy | Auto-Assign Rate | Duplicate Assignments | Capacity Violations | Mean Pickup ETA | p95 Pickup ETA | Jain's Fairness Index | Workload StdDev |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline 1: Nearest Agent | 100.0% | 0 | 0 | 54.4 s | 84.7 s | 0.7746 | 1.027 |
| Baseline 2: First Acceptance | 100.0% | 0 | 0 | 127.7 s | 209.2 s | 0.6815 | 1.599 |
| Baseline 3: Least-Loaded | 100.0% | 0 | 0 | 53.8 s | 84.3 s | 0.6836 | 1.179 |
| Baseline 4: Longest-Waiting | 100.0% | 0 | 0 | 121.0 s | 185.5 s | 0.7645 | 0.471 |
| **GPFD Proposed** | **100.0%** | **0** | **0** | **96.3 s** | **171.6 s** | **0.9328** | **0.745** |

> **Methodology & Limitation Note:** Synthetic benchmark models fixed detour factors over deterministic hash coordinates with homogeneous shift windows; real-world performance depends on OSRM latency, spatial demand skew, and browser GPS continuity.

---

## 6. Running the Durable Worker & CLI

- **In-Process Worker (Dev Default):** Enabled via `DISPATCH_ENABLE_BACKGROUND_WORKER=True` in `app.main` lifespan (disabled automatically during `pytest`).
- **Standalone Worker (Production Multi-Worker):**
  - Windows PowerShell: `.\backend\venv\Scripts\python.exe -m app.cli run-dispatch-worker --interval 1.0`
  - Ubuntu / Linux (`systemd` / Docker): `./venv/bin/python -m app.cli run-dispatch-worker --interval 1.0`
- **Synthetic Benchmark CLI:** `python -m app.cli benchmark-gpfd`
