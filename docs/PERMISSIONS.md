# LogiFlows Permissions & Authorization Matrix

This document defines the Role-Based Access Control (RBAC) and Multi-Tenant Isolation architecture implemented in the LogiFlows Courier Management System.

---

## 1. User Roles

| Role | Value | Description |
|---|---|---|
| **Super Admin** | `super_admin` | Global platform administrator. Manages organizations, system configuration, and views global statistics across all tenants. |
| **Organization Admin** | `org_admin` | Tenant administrator. Manages branches, employees, vehicles, and operations strictly within their own organization. |
| **Branch Manager** | `branch_manager` | Branch operational lead. Manages shipments, delivery personnel, and fleet assigned to their specific branch. |
| **Delivery Agent** | `delivery_agent` | Field delivery employee. Updates parcel status, scans QR custody codes, confirms Proof of Delivery (POD). |
| **Customer** | `customer` | Consignor/Consignee. Books shipments, tracks shipments, cancels eligible bookings, views personal shipment history. |

---

## 2. Tenant Isolation Rules

1. **Anti-Leakage Principle (404 on Cross-Tenant Access):**
   - Attempting to view, update, delete, or scan resources belonging to a different organization returns `HTTP 404 Not Found` (never `403 Forbidden` or `200 OK`). This prevents cross-tenant existence enumeration attacks.
2. **Customer Data Scoping:**
   - Customers can only read and manage shipments where `customer_id == current_user.id`. Access to other customers' orders returns `404 Not Found`.
3. **Public Tracking:**
   - `GET /api/v1/tracking/public/{tracking_number}` is unauthenticated and returns sanitized operational milestones without exposing full sender/recipient contact or financial details.
4. **Token Security & Invalidation:**
   - Both access tokens and refresh tokens contain unique cryptographically random `jti` identifiers.
   - Revocation store (`revoked_tokens`) blacklists tokens upon logout, refresh-token rotation (single-use enforcement), and password reset.

---

## 3. Comprehensive Endpoint-by-Role Matrix

| HTTP Method | Endpoint Path | Allowed Roles | Tenant Scoping Rule | Cross-Tenant Response |
|---|---|---|---|---|
| **POST** | `/api/v1/auth/register` | Public | Creates customer profile only | N/A |
| **POST** | `/api/v1/auth/login` | Public | Validates credentials; returns JWT tokens | N/A |
| **POST** | `/api/v1/auth/refresh` | Public (Bearer) | Validates refresh token; rotates and revokes old | `401 Unauthorized` |
| **POST** | `/api/v1/auth/logout` | Authenticated | Revokes access and refresh tokens | `401 Unauthorized` |
| **GET** | `/api/v1/auth/me` | Authenticated | Returns current profile | `401 Unauthorized` |
| **PUT** | `/api/v1/auth/change-password` | Authenticated | Validates old password; revokes active token | `400 Bad Request` |
| **GET** | `/api/v1/organizations` | Super Admin | Global list of organizations | `403 Forbidden` |
| **POST** | `/api/v1/organizations` | Super Admin | Creates new organization | `403 Forbidden` |
| **GET** | `/api/v1/branches` | Authenticated | Scoped to `current_user.organization_id` | Empty list / 404 |
| **POST** | `/api/v1/branches` | Super Admin, Org Admin | Scoped to user's organization | `403 Forbidden` |
| **GET** | `/api/v1/branches/{id}` | Authenticated | Must belong to user's organization | `404 Not Found` |
| **PUT** | `/api/v1/branches/{id}` | Super Admin, Org Admin | Must belong to user's organization | `404 Not Found` |
| **DELETE** | `/api/v1/branches/{id}` | Super Admin, Org Admin | Must belong to user's organization | `404 Not Found` |
| **GET** | `/api/v1/employees` | Branch Manager, Org Admin, Super Admin | Scoped to organization (and branch for Branch Mgr) | Filtered list |
| **POST** | `/api/v1/employees` | Branch Manager, Org Admin, Super Admin | BM can only onboard Delivery Agents for their branch | `403 Forbidden` |
| **GET** | `/api/v1/employees/{id}` | Branch Manager, Org Admin, Super Admin | Must belong to user's organization/branch | `404 Not Found` |
| **PUT** | `/api/v1/employees/{id}` | Branch Manager, Org Admin, Super Admin | Must belong to user's organization/branch | `404 Not Found` |
| **GET** | `/api/v1/employees/{id}/workload` | Branch Manager, Org Admin, Super Admin | Must belong to user's organization/branch | `404 Not Found` |
| **GET** | `/api/v1/customers` | Staff (Super Admin, Org Admin, BM, Agent) | Scoped to customers active in user's organization | Filtered list |
| **GET** | `/api/v1/customers/{id}` | Authenticated | Self (Customer) or Org Staff | `404 Not Found` |
| **GET** | `/api/v1/customers/{id}/parcels` | Authenticated | Self (Customer) or Org Staff (scoped to org) | `404 Not Found` |
| **POST** | `/api/v1/parcels/quote` | Public / All | Pure rate calculator | N/A |
| **POST** | `/api/v1/parcels` | All Roles | Customer creates for self; Staff for their org | `400 Bad Request` |
| **GET** | `/api/v1/parcels` | All Roles | Customer sees own; Staff sees org/branch parcels | Filtered list |
| **GET** | `/api/v1/parcels/{tracking_no}` | All Roles | Customer sees own; Staff sees org parcels | `404 Not Found` |
| **POST** | `/api/v1/parcels/{tracking_no}/cancel` | All Roles | Self or org staff for BOOKED state only | `404 Not Found` / `400` |
| **GET** | `/api/v1/parcels/{tracking_no}/label` | All Roles | Self or org staff only | `404 Not Found` |
| **POST** | `/api/v1/assignments` | Branch Manager, Org Admin, Super Admin | Parcel, agent, and vehicle must belong to tenant | `404 Not Found` |
| **GET** | `/api/v1/assignments` | Staff | Scoped to agent (Agent) or org (Admin/BM) | Filtered list |
| **PUT** | `/api/v1/assignments/{id}/status` | Staff | Agent can only update own; BM/Admin own org | `404 Not Found` |
| **GET** | `/api/v1/vehicles` | Staff | Scoped to organization fleet | Filtered list |
| **POST** | `/api/v1/vehicles` | Branch Manager, Org Admin, Super Admin | Registered under user's organization | `403 Forbidden` |
| **GET** | `/api/v1/vehicles/{id}` | Staff | Must belong to user's organization | `404 Not Found` |
| **PUT** | `/api/v1/vehicles/{id}` | Branch Manager, Org Admin, Super Admin | Must belong to user's organization | `404 Not Found` |
| **GET** | `/api/v1/tracking/public/{tracking_no}` | Public | Sanitized public tracking data | `404 Not Found` |
| **POST** | `/api/v1/tracking/{tracking_no}/update` | Staff | Milestone updates for user's organization parcel | `404 Not Found` |
| **POST** | `/api/v1/custody/scan` | Staff | Scans parcel within staff's organization | `404 Not Found` |
| **GET** | `/api/v1/custody/{tracking_no}/history` | Staff | Audit chain for user's organization parcel | `404 Not Found` |
| **GET** | `/api/v1/analytics/dashboard` | All Roles | Metric cards and charts scoped to role & tenant | Isolated statistics |
| **GET** | `/api/v1/analytics/export/csv` | Staff | Exports parcel rows scoped to organization | Scoped CSV download |
| **POST** | `/api/v1/linehaul/bags` | Branch Manager, Org Admin, Super Admin | BM scoped to `origin_branch_id` in own org | `404 Not Found` / `403` |
| **GET** | `/api/v1/linehaul/bags` | Branch Manager, Org Admin, Super Admin | Scoped to organization (and origin/dest branch for BM) | Filtered list |
| **GET** | `/api/v1/linehaul/bags/{id}` | Branch Manager, Org Admin, Super Admin | Must belong to user's organization/branch | `404 Not Found` |
| **POST** | `/api/v1/linehaul/bags/{id}/parcels` | Branch Manager, Org Admin, Super Admin | Origin branch operator or Org/Super Admin | `404 Not Found` / `403` |
| **DELETE** | `/api/v1/linehaul/bags/{id}/parcels/{parcel_id}` | Branch Manager, Org Admin, Super Admin | Origin branch operator or Org/Super Admin | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/bags/{id}/seal` | Branch Manager, Org Admin, Super Admin | Origin branch operator; non-empty OPEN bag | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/bags/{id}/debag` | Branch Manager, Org Admin, Super Admin | Destination branch operator; RECEIVED bag only | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/manifests` | Branch Manager, Org Admin, Super Admin | BM scoped to `origin_branch_id` in own org | `404 Not Found` / `403` |
| **GET** | `/api/v1/linehaul/manifests` | Staff | Scoped to org (BM: origin/dest branch; Agent: driver_id) | Filtered list |
| **GET** | `/api/v1/linehaul/manifests/{id}` | Staff | Must match org/branch/assigned driver scope | `404 Not Found` |
| **POST** | `/api/v1/linehaul/manifests/{id}/items` | Branch Manager, Org Admin, Super Admin | Origin branch operator; DRAFT manifest | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/manifests/{id}/seal` | Branch Manager, Org Admin, Super Admin | Origin branch operator; non-empty DRAFT manifest | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/manifests/{id}/dispatch` | Branch Manager, Org Admin, Super Admin | Origin branch operator; atomic vehicle CAS lock | `404 Not Found` / `409` |
| **POST** | `/api/v1/linehaul/manifests/{id}/arrive` | Assigned Driver, Dest BM, Org Admin, Super Admin | Assigned `driver_id` or destination branch operator | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/manifests/{id}/reconcile` | Branch Manager, Org Admin, Super Admin | Destination branch operator; inward tally + hold/discrepancies | `404 Not Found` / `403` |
| **POST** | `/api/v1/linehaul/manifests/{id}/cancel` | Branch Manager, Org Admin, Super Admin | Origin branch operator; DRAFT/SEALED only | `404 Not Found` / `409` |
| **GET** | `/api/v1/linehaul/discrepancies` | Branch Manager, Org Admin, Super Admin | Scoped to org (and origin/dest branch for BM) | Filtered list |
| **POST** | `/api/v1/linehaul/discrepancies` | Branch Manager, Org Admin, Super Admin | Manifest within org/branch after dispatch | `404 Not Found` / `409` |
| **PATCH** | `/api/v1/linehaul/discrepancies/{id}` | Branch Manager, Org Admin, Super Admin | Scoped to org/branch; optional hold release to dest | `404 Not Found` |
| **POST** | `/api/v1/routes/preview` | Branch Manager, Org Admin, Super Admin | Branch within org/branch; stateless preview | `403` / `404` / `422` |
| **POST** | `/api/v1/routes` | Branch Manager, Org Admin, Super Admin | Branch, parcels, vehicle, driver within org/branch | `404` / `409` / `422` |
| **GET** | `/api/v1/routes` | Staff (`DELIVERY_AGENT`, `BRANCH_MANAGER`, `ORG_ADMIN`, `SUPER_ADMIN`) | Agent sees own `driver_id`; BM sees branch; OA sees org | Filtered list |
| **GET** | `/api/v1/routes/{id}` | Staff (scoped) | Org/branch match; Agent only if `driver_id == user.id` | `404 Not Found` |
| **POST** | `/api/v1/routes/{id}/reoptimize` | Branch Manager, Org Admin, Super Admin | Org/branch match + optimistic `version_id` check | `404` / `409` / `422` |
| **POST** | `/api/v1/routes/{id}/dispatch` | Branch Manager, Org Admin, Super Admin | Atomic CAS vehicle lock + assignments + transitions | `404` / `409` / `422` |
| **POST** | `/api/v1/routes/{id}/start` | Staff (scoped) | Assigned driver or branch manager+ on DISPATCHED route | `404 Not Found` / `409` |
| **POST** | `/api/v1/routes/{id}/stops/{stop_id}/update` | Staff (scoped) | Assigned driver or BM+; GPS bounds & state machine sync | `404` / `409` / `422` |
| **POST** | `/api/v1/routes/{id}/cancel` | Branch Manager, Org Admin, Super Admin | Org/branch match; reverts vehicle, stops, assignments | `404 Not Found` / `409` |
| **GET** | `/api/v1/organizations/authorized` | Authenticated Staff / Super Admin | Super Admin sees all active organizations; tenant staff sees only own company | Empty / `403` |
| **GET** | `/api/v1/branches/hubs` | Authenticated Staff | Scoped via `resolve_scoped_org_id` (`X-Organization-Id` honored for `SUPER_ADMIN` only) | `403` / empty |
| **GET** | `/api/v1/branches/{id}/details` | Authenticated Staff | Must belong to active company scope | `404 Not Found` |
| **POST** | `/api/v1/branches/{id}/assign-hub` | Org Admin, Super Admin | Branch and target hub must belong to same company scope | `404` / `409` / `422` |
| **GET** | `/api/v1/branches/{id}/suggest-hub` | Org Admin, Super Admin | Candidate hubs within company scope scored by OSRM road travel + capacity | `404 Not Found` |
| **POST** | `/api/v1/vehicles/{id}/assign-driver` | Branch Manager, Org Admin, Super Admin | Vehicle and driver must belong to same company; rejects conflicts/maintenance/unavailable | `404` / `409` |
| **GET/POST** | `/api/v1/agents/me/availability`, `/location` | Delivery Agent, Branch Mgr, Org Admin, Super Admin | Authenticated JWT owner (`current_user.id`) only; verifies TN boundaries and GPS accuracy | `401` / `403` / `422` |
| **GET** | `/api/v1/agents/me/stream` | Authenticated Staff | Stream token (`st_...`) or JWT owner channel subscription only | `401 Unauthorized` |
| **GET/POST** | `/api/v1/dispatch/offers/me`, `/{offer_id}/accept`, `/{offer_id}/decline` | Authenticated Staff | Owner-only (`offer.agent_user_id == current_user.id`); PII masked until `SELECTED` | `403 Forbidden` / `409` |
| **POST** | `/api/v1/dispatch/assignments/{id}/optimize-pickup-route` | Assigned Delivery Agent, BM, Org Admin, Super Admin | Assigned `employee_id == current_user.id` (for Agent) or org staff | `403` / `404` |
| **GET** | `/api/v1/parcels/{tracking_no}/pickup-status` | Customer (owner), Staff (org) | Customer owns consignment or staff within tenant; masks sensitive phone prior to pickup confirmation | `404 Not Found` |
| **GET/POST** | `/api/v1/dispatch/requests`, `/{id}/retry`, `/{id}/manual-assign`, `/{id}/cancel`, `/metrics` | Branch Manager, Org Admin, Super Admin | Scoped strictly via `resolve_scoped_org_id` and branch scope | `404 Not Found` / `403` |
| **GET/PATCH** | `/api/v1/dispatch/policies`, `/{policy_id}` | Org Admin, Super Admin | Org Admin modifies own tenant only (`allow_cross_company` restricted to `SUPER_ADMIN`) | `403` / `404` |
| **GET/POST** | `/api/v1/notifications`, `/{id}/read`, `/read-all` | Authenticated (All Roles) | User-scoped alerts (`DELIVERY_OTP` excluded from staff/agent feeds) | `403` / `404` |
| **GET/POST** | `/api/v1/lifecycle/agents/me/tasks`, `/parcels/{tn}/next-action`, `/parcels/{tn}/confirm-pickup` | Authenticated Staff | Scoped to tenant & active assignment (`DELIVERY_AGENT` restricted to own assignment) | `403` / `404` |
| **POST/GET** | `/api/v1/lifecycle/handovers/initiate`, `/{id}/confirm`, `/pending` | Authenticated Staff | Two-party enforcement (`initiated_by_id != current_user.id`) + QR validation + tenant isolation | `403` / `404` |
| **GET/POST** | `/api/v1/lifecycle/sorting-queue`, `/parcels/{tn}/sort`, `/linehaul/auto-allocate`, `/linehaul/manifests/{id}/verify-item-load` | Branch Mgr, Org Admin, Super Admin | Scoped to origin branch/org (`verify-item-load` also accessible to assigned staff) | `403` / `404` |
| **GET/POST** | `/api/v1/lifecycle/exceptions`, `/{id}/resolve` | Branch Mgr, Org Admin, Super Admin | Org/branch isolation | `403` / `404` |
| **POST** | `/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation`, `/complete-delivery-with-otp` | Staff (assigned agent or manager+) | Never exposes plaintext receiver OTP to agent response | `403` / `404` / `409` |
| **GET/POST** | `/api/v1/confirm-delivery/{token}`, `/resend-otp`, `/verify-and-complete` | Receiver (High-Entropy Token) | 6-digit keyed HMAC OTP (300s expiry, max 5 attempts lock), signature hash, replay guard | `400` / `409` / `423` / `429` |
| **GET** | `/api/v1/lifecycle/workflow-mode` | Public / All | Returns `logistics_workflow_mode` (`manual` default) and feature flags | N/A |
| **GET/POST** | `/api/v1/parcels/{tn}/branch-recommendations`, `/{tn}/review` | Branch Mgr, Org Admin, Super Admin | Tenant/branch scoped manual booking review (`APPROVE`/`REQUEST_CORRECTION`/`REJECT`) & branch plan confirmation | `403` / `404` / `409` |
| **GET** | `/api/v1/assignments/eligible-agents` | Branch Mgr, Org Admin, Super Admin | Tenant-scoped agent directory filtered by branch, city, district, availability, vehicle type, radius | `403` / `404` |
| **POST** | `/api/v1/lifecycle/assignments/{id}/accept`, `/decline` | Assigned Staff (`employee_id == user.id`) | Explicit agent acceptance or pre-pickup decline returning parcel to manual queue | `403` / `404` / `409` |
| **GET** | `/api/v1/lifecycle/operations-center` | Branch Mgr, Org Admin, Super Admin | 12-stage live queue overview scoped by company/branch/district/city/search | `403` |
| **POST** | `/api/v1/linehaul/manifests/{id}/accept` | Assigned Driver (`driver_id == user.id`) | Driver accepts intercity manifest before departing via `/manifests/{id}/dispatch` | `403` / `404` / `409` |

---

## 4. Header-Based Company Context Rules (`X-Organization-Id`)

- **`SUPER_ADMIN` Context Switching:** When `SUPER_ADMIN` includes `X-Organization-Id: <org_id>`, `resolve_scoped_org_id` (`backend/app/dependencies/auth_deps.py`) scopes analytics, branches, hubs, employees, vehicles, parcels, and routes to `<org_id>`.
- **Non-Super-Admin Lockout (`403`):** Any non-super-admin staff member passing an `X-Organization-Id` header referencing a different organization immediately receives **`HTTP 403 Forbidden`**.

