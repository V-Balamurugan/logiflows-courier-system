# LogiFlows Phase Recovery & Rebuild Plan

This plan restores verified Track & Custody integrity from commit `fcd5155` as a behavioral audit baseline without discarding tested Phase 14 (Linehaul) and Phase 15 (Route Optimization) assets, executing strictly in dependency order on `feature/tamil-nadu-logistics-rebuild`.

---

## Recovery Principle (Non-Destructive)

- Backup branch `backup/pre-tn-rebuild` preserves commit `3cc0d72`.
- Database pre-rebuild snapshot saved at `artifacts/backups/logiflows_pre_rebuild.db`.
- No existing Alembic history is deleted; all schema additions land via forward, PostgreSQL-compatible Alembic revisions (`upgrade` + `downgrade`).

---

## Ordered Execution Stages

1. **Stage 1 — Baseline Preservation & CSV Dataset Validator:**
   - Checkpoint verified Phase 15 Company-Hierarchy + UI code on `feature/tamil-nadu-logistics-rebuild`.
   - Enhance `tamil_nadu_company_service.py` + `cli.py` with dry-run validation, strict Tamil Nadu + 6-digit PIN checks, duplicate detection, and JSON/console import report generation.
2. **Stage 2 — Track & Custody Hardening (`Phase 13` Recovery):**
   - Fix transaction atomicity in `CustodyService.process_scan` (`commit=False` on state machine until `CustodyScan` is appended).
   - Add append-only custody audit columns (`previous_custodian_id`, `new_custodian_id`, `previous_location`, `new_location`, `employee_role`, `vehicle_id`, `scan_reference`, `evidence_reference`, `Parcel.current_custodian_id`, `current_branch_id`, `current_vehicle_id`).
   - Add duplicate scan protection (`scan_reference` idempotency + duplicate status transition prevention).
   - Extend `ParcelStatus` & `ShipmentStateMachine` transitions for `SORTED`, `AT_ORIGIN_HUB`, `AT_DESTINATION_HUB`, `PICKUP_FAILED`, `RETURN_IN_TRANSIT`, `RETURNED_TO_SENDER`, while keeping direct local branch shortcuts intact.
3. **Stage 3 — Intermediate Phase Verification & Vehicle Expansion (`Phase 14` + Fleet):**
   - Extend `VehicleType` (`LIGHT_COMMERCIAL`, `MEDIUM_TRUCK`, `HEAVY_TRUCK`, `CONTAINER_TRUCK`), add `vehicle_code`, `fuel_type`, `mileage_kmpl` / fuel cost support cleanly.
   - Verify audit logging across sensitive operations and POD / return-to-sender end-to-end transitions.
4. **Stage 4 — Configurable Tamil Nadu Seed Profiles & Private Credentials (`Small` / `Standard` / `Full`):**
   - Implement deterministic provisioning in `demo_seed_service.py`:
     - `small` (5 orgs across top cities)
     - `standard` (**29 orgs across all 29 dataset cities**, **8 named regional hubs**, **29+ city branches**, deterministic TN employee rosters per branch & hub, unique per-user `logiflow.example` emails & `secrets` passwords written strictly to `artifacts/private/demo_credentials.csv`, never resetting existing passwords on re-seed, **`DEMO-TN-...` fleet**, and **500 classified sample parcels** across the 8 required scenarios)
     - `full` (configurable across up to 2,238 orgs)
   - Preserve fast baseline `seed-demo` compatibility for GitHub Actions E2E CI.
5. **Stage 5 — Complete Phase 15 Route Optimization (Tamil Nadu):**
   - Add genuine weighted-graph **Dijkstra** and **A\*** solvers alongside **Nearest Neighbor**, **2-Opt**, **OR-Tools CVRP / VRPTW / PDP**, and **OSRM** road geometry.
   - Compute real distance saved, travel time saved, estimated fuel/cost saved (per vehicle mileage), and explicit reasons for unassigned parcels / infeasible routes.
   - Add & benchmark all 12 intercity + 5 intracity Tamil Nadu routes and 100-parcel multi-vehicle optimization scenario.
6. **Stage 6 — Full Multi-Layer Verification & Documentation:**
   - Run `alembic upgrade head` & `alembic check` (including PostgreSQL compatibility review), `pytest`, `vitest`, `tsc -b`, `oxlint`, `vite build`, `playwright` full E2E, `pip-audit`, `npm audit`.
   - Author all 15 required markdown documents in `docs/`.
