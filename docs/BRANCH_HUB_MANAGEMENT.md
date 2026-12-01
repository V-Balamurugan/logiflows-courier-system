# Branch & Regional Hub Management Guide

LogiFlows supports both **hub-and-spoke logistics networks** and **hub-optional direct branch operations** across Tamil Nadu.

---

## 1. Facility Model (`Branch`)

Extended in `backend/app/models/branch.py` (Alembic revision `9a1b2c3d4e5f`):
- `is_hub` (`Boolean`): Distinguishes regional sorting terminals from local origin/destination offices.
- `hub_type` (`String`): e.g. `REGIONAL_HUB`, `SORTING_HUB`, `DISPATCH_CENTER`.
- `parent_hub_id` (`Integer`, self-referential FK with `use_alter=True`): Links a local branch to its serving hub. May remain `NULL` for standalone direct branches.
- `manager_id` (`Integer`, FK to `users.id` with `use_alter=True`): Designates the supervising branch/hub manager.
- `handling_capacity_kg` (`Float`): Facility sorting capacity used during hub recommendation scoring.
- `district` (`String`): Tamil Nadu administrative district.
- Geographic validation: Branch creation and updates validate coordinates against `point_in_tamil_nadu` (`backend/app/services/geography_service.py`), returning `HTTP 422 Unprocessable Entity` for coordinates outside Tamil Nadu.

---

## 2. Backend APIs (`backend/app/routers/branches.py`)

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/branches` | `GET` | Lists branches and hubs scoped to active company (`resolve_scoped_org_id`) with staff, fleet, shipment, and connected-branch counts |
| `/api/v1/branches` | `POST` | Creates a branch or regional hub with Tamil Nadu coordinate boundary enforcement |
| `/api/v1/branches/hubs` | `GET` | Returns hub facilities (`is_hub=True`) within company scope |
| `/api/v1/branches/{id}/details` | `GET` | Returns aggregated facility profile: `branch`, `employees`, `vehicles`, `shipments`, `connected_branches`, and `active_transfers` (`LinehaulManifest`) |
| `/api/v1/branches/{id}/assign-hub` | `POST` | Links a branch to a parent hub within the same organization (or clears `parent_hub_id` for direct mode) |
| `/api/v1/branches/{id}/suggest-hub` | `GET` | Recommends top candidate hubs using OSRM `/table` road travel matrix (or `1.30x` Haversine fallback when offline) weighted with facility load and `handling_capacity_kg` |

---

## 3. Frontend Workflows

### Branch Hubs & Sorting Network (`/branch-hubs` — `BranchHubsPage.tsx`)
- **Network View:** Interactive two-pane view showing each Regional Hub's connected local branches, active linehaul manifest transfer streams (`.lf-transfer-flow`), stationed vehicles, and a **Standalone / Direct Branches** section for hub-optional branches.
- **Tamil Nadu Map View:** Plots all hubs and local branches on `TamilNaduMap` bounded strictly to Tamil Nadu.
- **Connect Branch & Add Hub Modals:** Org/Super Admins can create hubs or connect a local branch using AI-suggested nearest road-matrix hub recommendations (`/branches/{id}/suggest-hub`).

### Branches Workspace (`/branches` — `BranchesPage.tsx`)
- Displays searchable cards showing facility code, city/district, hub badge, operating status, staff/fleet metrics, and quick **View Details**.
- Clicking **View Details** opens a responsive 5-tab `DetailDrawer`:
  1. **Overview:** Address, coordinates, capacity, manager, provenance badge.
  2. **Employees:** Assigned branch staff with designation & availability.
  3. **Vehicles:** Stationed vehicles & assigned drivers.
  4. **Shipments:** Recent origin/destination parcels.
  5. **Connected Hub:** Parent hub link or child spoke list + link to `/branch-hubs`.
