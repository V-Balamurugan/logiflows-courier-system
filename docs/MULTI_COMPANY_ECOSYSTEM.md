# LogiFlows — Centralized Intelligent Multi-Company Courier & Logistics Ecosystem

## 1. Architecture Overview

LogiFlows connects independent Tamil Nadu courier companies through a centralized digital ecosystem combining tenant isolation, role-based access control (RBAC), partner collaboration agreements, unified shipment tracking, transparent tariff comparison, GST billing & settlement protection, operational AI analytics, and B2B REST adapters.

### Trust & Lifecycle Tiers
- **Directory Companies (`LogisticsCompany`)**: `2,238` Tamil Nadu companies imported from `LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv` with preserved dataset GPS coordinates (`coords_source` / provenance tags). Directory-only entries do not accept bookings directly until onboarded.
- **Organization Onboarding Statuses (`Organization.onboarding_status`)**:
  - `DIRECTORY_LISTED` / `ONBOARDING_PENDING` / `VERIFICATION_PENDING`
  - `VERIFIED` / `ACTIVE` — Authorized for customer comparison, booking, linehaul, and partner contracts.
  - `DEMO_ONLY` — Demonstration courier tenant seeded from uploaded demo dataset (`is_demo=True`).
  - `SUSPENDED` — Blocked from recommendations and new bookings.

---

## 2. Dataset Integration & Credential Security

- **CLI Importer**: `python -m app.cli import-tn-ecosystem` (`backend/app/services/branch_employee_importer.py`)
- **Latest Live Import Results (`backend/logiflows.db`)**:
  - Rows scanned: `2,238` (`29` cities, `39` CSV columns, UTF-8 BOM safe)
  - Organizations created: `2,209` (non-destructive against existing verified orgs)
  - Branches imported: `2,238`
  - Individual employee accounts imported: `8,952` (`branch_manager`, `operations_staff`, `pickup_agent`, `delivery_agent`)
  - Optional branch desk logins (`is_demo_branch_login=True`): `2,238`
  - Demonstration vehicles (`DEMO-VEH-*`): `6,714`
  - Demonstration hubs (`seed_demo_hubs=True`): `6`
  - Rejected rows: `0` (`elapsed_ms`: `19960.52`)
- **Security Controls**:
  - Original CSV excluded from git via `.gitignore` (`*Branch_Employee*.csv`).
  - All passwords stored strictly as Bcrypt hashes (`rounds=4` for fast demo bulk seeding; production/onboarding accounts use standard cost). Zero plaintext passwords stored or returned via APIs.
  - Shared branch demo logins (`is_demo_branch_login=True`) are blocked (`403 Forbidden`) from sensitive organization governance, partner agreements, pricing tariffs, and settlement approvals.
  - `is_demo=True` users are isolated from non-demo production organizations (`auth_deps.py`).
  - Idempotent re-runs check `source_branch_id`, `email`, and existing branch vehicle sets (`0` duplicates created on repeat runs).

---

## 3. Core Ecosystem Capabilities & API Endpoints (`/api/v1`)

| Capability | Key Models | Primary Endpoints |
| :--- | :--- | :--- |
| **Platform Admin & Onboarding** | `Organization`, `LogisticsCompany` | `GET /platform/overview`, `POST /platform/onboarding`, `PATCH /platform/onboarding/{org_id}/status` |
| **Centralized Admin & Directory** | `Organization`, `LogisticsCompany`, `Branch`, `BranchHub`, `User`, `Vehicle`, `Parcel` | `GET /centralized/filter-options`, `GET/PATCH/DELETE /centralized/companies`, `GET /centralized/{organizations,customers,branches,hubs,employees,vehicles,shipments}`, `POST/PATCH/DELETE /customers`, `POST/PATCH/DELETE /organizations`, `POST/PATCH/DELETE /{branches,employees,vehicles}` |
| **Users, Access & Audit Logs** | `User`, `AccountInvitation`, `AuditLog` | `GET /users`, `POST /users/invite`, `POST /users/accept-invite`, `PATCH /users/{id}/access`, `POST /users/{id}/revoke-sessions`, `POST /users/{id}/reset-password`, `GET /audit-logs` |
| **Inter-Company Collaboration** | `PartnerAgreement`, `InterCompanyTransfer` | `GET /partners`, `POST /partners/agreements`, `POST /partners/agreements/{id}/respond`, `GET /transfers`, `POST /transfers`, `POST /transfers/{id}/action` |
| **Customer Carrier Comparison** | `CompanyPricingRule`, `Organization`, `Branch` | `POST /bookings/recommendations` (`FASTEST` / `LOWEST_PRICE`) |
| **Billing & Partner Settlements** | `CompanyPricingRule`, `Invoice`, `PartnerSettlement` | `POST /billing/pricing-rules`, `GET /billing/invoices`, `POST /billing/invoices/{parcel_id}`, `GET /billing/settlements`, `POST /billing/settlements/{id}/action` |
| **AI ETA & Delay Risk Analytics** | `AIModelRegistry` | `GET /ai/models`, `POST /ai/models/train`, `POST /ai/models/{id}/activate`, `GET /ai/shipments/{tracking_or_id}/insights`, `GET /ai/utilization` |
| **Notifications & B2B Sync** | `NotificationRecord`, `ExternalIntegration`, `IntegrationSyncLog` | `GET /notifications`, `GET /integrations`, `POST /integrations`, `POST /integrations/{id}/sync-shipment` |

### Continuous Inter-Company Tracking & Handover Invariants
- Parcels track `booking_organization_id` (original booking carrier) alongside `current_owner_organization_id` (active custody carrier) under a single continuous `tracking_number`.
- Inter-company transfers fail with `403 Forbidden` unless an `ACTIVE` `PartnerAgreement` authorizes `allow_last_mile_transfer`.
- Advancing a transfer through `ACCEPT` → `DISPATCH` → `RECEIVE_HANDOVER` updates branch/company custody, appends tracking/custody events, and creates a `PartnerSettlement` guarded by `409 Conflict` duplicate payout checks.
- Unified public and internal journey timelines (`/tracking/public/{tracking_number}/journey`, `/shipments/{tracking_or_id}/journey`) surface `booking_company_name`, `current_owner_company_name`, and `inter_company_transfers`.

### Fleet & Driver Eligibility Enforcement
- `validate_driver_vehicle_eligibility` checks `User.licensed_vehicle_types` against `Vehicle.vehicle_type` before vehicle assignment, returning `400 Bad Request` on license mismatch.

---

## 4. Verification Snapshot (Latest Observed Gate)
- **Database Schema**: `alembic upgrade head` (`9e5f6a7b8c9d`) & `alembic check` -> `No new upgrade operations detected.`
- **Backend Automated Tests**: `pytest --cov=app --cov-report=term-missing -q` -> `187 passed` (`87%` coverage across `18,302` statements), including complete CRUD, safe-deletion, anonymization, RBAC, order-edit & driver-optimization tests (`backend/app/tests/test_complete_crud_and_lifecycle.py`), centralized platform tests (`backend/app/tests/test_centralized_platform.py`), and multi-company ecosystem tests (`backend/app/tests/test_multi_company_ecosystem.py`).
- **Frontend Static Analysis & Unit Tests**: `oxlint` (`0` errors), `tsc -b && vite build` (`1.30s`), `vitest run` (`56 passed` across `11` test files).
- **End-to-End Browser Verification**: `npx playwright test` -> `72 passed` (`Desktop Chrome` `24/24`, `Mobile Chrome` `24/24`, `Tablet` `24/24`), including `Journey 22`, `Journey 23`, and `Journey 24` across `/branch-organizations`, `/customers`, `/users-access`, and `/audit-logs`.
- **Dependency Security**: `pip_audit` (`No known vulnerabilities found`), `npm audit --audit-level=high` (`found 0 vulnerabilities`).
