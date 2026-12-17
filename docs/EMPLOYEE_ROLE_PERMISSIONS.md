# Employee Roles, Designations & Access Permissions

## Role Hierarchy (`UserRole`)
LogiFlows reuses 5 core RBAC tiers (`SUPER_ADMIN > ORG_ADMIN > BRANCH_MANAGER > DELIVERY_AGENT > CUSTOMER`) combined with `User.designation` and `User.department` for operational granularity:

| Operational Title (`designation`) | Mapped `UserRole` | Operational Scope |
|---|---|---|
| Platform Super Admin | `SUPER_ADMIN` | All companies, `X-Organization-Id` context switch, audit logs, system setup |
| Organization Admin / Operations Manager | `ORG_ADMIN` | Company-locked tenant admin, branches, hubs, staff, fleet, route reports |
| Branch Admin / Branch Manager / Hub Manager | `BRANCH_MANAGER` | Assigned branch/hub operations, bookings, custody inward/outward, linehaul |
| Booking Staff / Dispatcher / Customer Support | `BRANCH_MANAGER` | Booking creation, dispatch scheduling, manifest/route assignment |
| Sorting / Warehouse / Driver / Delivery Agent | `DELIVERY_AGENT` | Field pickup, sorting scans, GPS telemetry submission, route stops, POD |
| Customer | `CUSTOMER` | Self-service parcel booking, personal shipments, sanitized tracking |

---

## Multi-Tenant Enforcement
- Every staff query filters by `resolve_scoped_org_id` (`backend/app/dependencies/auth_deps.py`).
- Non-Super-Admin users passing a foreign `X-Organization-Id` header receive **`HTTP 403 Forbidden`**.
- Single-resource access across tenant boundaries returns **`HTTP 404 Not Found`** to prevent resource enumeration.
- Privilege escalation is prevented at employee creation (`POST /api/v1/employees` blocks assigning rank `>=` caller).
