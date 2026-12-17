# Company-Based Operational Architecture

LogiFlows connects all logistics entities inside an authenticated **Company Operational Hierarchy** while preserving strict multi-tenant boundaries.

---

## 1. End-to-End Entity Hierarchy

```
LogisticsCompany (Master CSV Dataset, anchored by CIN)
  └── Organization (Authorized Operational Tenant, organization_id)
        ├── Regional Branch Hubs (Branch.is_hub = True, hub_type, handling_capacity_kg)
        │     └── Local Branches (Branch.parent_hub_id -> Hub)
        ├── Standalone / Direct Branches (Branch.parent_hub_id = None, hub-optional)
        │     ├── Employees & Fleet Drivers (User.branch_id, employee_code, designation, availability_status)
        │     ├── Fleet Vehicles (Vehicle.branch_id, assigned_employee_id, current_latitude/longitude)
        │     └── Consignments & QR Custody (Parcel.origin_branch_id -> dest_branch_id)
        ├── Optimized Multi-Stop Routes (DeliveryRoute -> RouteStop -> OSRM / OR-Tools / 2-Opt)
        └── Real-Time Telemetry & POD (SSE stream, deviation alerts, auto-reroute, signature/photo POD)
```

---

## 2. Multi-Company Context & Tenant Scoping (`CompanyContext`)

### Backend Context Resolution
- Implemented in `backend/app/dependencies/auth_deps.py` via `resolve_scoped_org_id`:
  - **`SUPER_ADMIN`**: Can inspect all authorized companies via `GET /api/v1/organizations/authorized` and pass an explicit `X-Organization-Id` request header to switch active company context cleanly across Analytics, Branches, Branch Hubs, Employees, Vehicles, Parcels, and Routes.
  - **Non-Super-Admin Staff (`ORG_ADMIN`, `BRANCH_MANAGER`, `DELIVERY_AGENT`)**: Strictly locked to their token's `current_user.organization_id`. Supplying a mismatched `X-Organization-Id` header raises **`HTTP 403 Forbidden`**.
- All single-resource lookups (`/branches/{id}/details`, `/vehicles/{id}/assign-driver`, `/parcels/{tracking_no}`, `/routes/{id}`) still enforce cross-tenant **`HTTP 404 Not Found`** to prevent existence enumeration (`ADR-001`).

### Frontend Context Persistence
- Managed by `frontend/src/contexts/CompanyContext.tsx` and synced with `frontend/src/api/client.ts`:
  - Selected organization (`selectedOrganizationId`) and branch filter (`selectedBranchId`) persist in `localStorage` and are cleared cleanly on `AuthContext.logout()`.
  - Axios interceptor automatically attaches `X-Organization-Id` on API calls when a `SUPER_ADMIN` selects an active company.
  - Changing company or branch invalidates TanStack Query caches and increments `contextVersion`, causing Overview, Branches, Hubs, Employees, Vehicles, Route Planner, Live Tracking, and Route History views to refresh deterministically with zero stale cross-company leakage.

---

## 3. Role Scopes Within a Company

| Role | Authorized Company Selector | Branch Filter Scope | Operational Responsibilities |
|---|---|---|---|
| `SUPER_ADMIN` | Full cross-company switch | Any company branch or `ALL` | Multi-company oversight, seeding verification, global dispatch governance |
| `ORG_ADMIN` | Locked to own company | Any branch within company or `ALL` | Branch/hub creation, fleet/staff administration, company route planning & tracking |
| `BRANCH_MANAGER` | Locked to own company | Locked to `user.branch_id` | Branch dispatch, driver assignment, custody verification, route management |
| `DELIVERY_AGENT` | Locked to own company | Own assigned route/assignments | Driver mobile mode, live GPS pings, stop updates, QR scans, Proof of Delivery |
| `CUSTOMER` | Self-service portal | Own consignments only | Consignment booking, rate quotes, public/self parcel tracking |
