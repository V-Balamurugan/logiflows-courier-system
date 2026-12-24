# LogiFlows Global Limited - Enterprise Full-Stack Courier Management System

[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TypeScript-61DAFB?style=flat-square&logo=react)](https://reactjs.org/)
[![Tailwind CSS](https://img.shields.io/badge/Styling-Tailwind%20CSS%20v4-38B2AC?style=flat-square&logo=tailwind-css)](https://tailwindcss.com/)
[![SQLAlchemy](https://img.shields.io/badge/ORM-SQLAlchemy%202.x-D71F00?style=flat-square)](https://www.sqlalchemy.org/)
[![Docker](https://img.shields.io/badge/Deployment-Docker%20Compose-2496ED?style=flat-square&logo=docker)](https://www.docker.com/)

LogiFlows Global Limited is a centralized, production-oriented Courier and Logistics Management Platform connecting independent courier companies across Tamil Nadu through one unified administration workspace. Built with clean modular architecture, it eliminates mandatory global company-switching while enforcing strict tenant/branch isolation, individual account invitations and session revocation, volumetric pricing, QR custody verification, and real-time OpenStreetMap route optimization.

---

### 19. Phase 21 — Complete Local Infrastructure & Future Cloud Readiness
- **Local-First Infrastructure Stack:** Configures `logiflows_local` PostgreSQL 16 (`localhost:5432`), Redis (`localhost:6379`), FastAPI (`localhost:8000`), Vite/Nginx (`localhost:5173`), optional Firebase Emulators (`9099`/`9000`/`4000`), and optional self-hosted OSRM (`http://localhost:5000`) inside [`docker-compose.virudhunagar.yml`](docker-compose.virudhunagar.yml) with [`scripts/local-dev.ps1`](scripts/local-dev.ps1) / [`scripts/local-dev.sh`](scripts/local-dev.sh) and Virudhunagar OSRM build scripts (`deploy/osrm/prepare_virudhunagar_osrm.*`).
- **Offline Adapters & Safe Dev Simulation Controls:** Adds pluggable local filesystem storage (`LocalStorageAdapter` -> `STORAGE_PROVIDER=local`), configurable OTP expiry/attempt limits, restricted non-production OTP inbox (`GET /api/v1/notifications/dev-otp-inbox`, blocked in production and closed to `DELIVERY_AGENT`), `TEST_TRANSACTION` payment simulator labeling, explicit `traffic_available: false` routing metadata, configurable `VITE_MAP_TILE_URL` Leaflet tiles with offline tile fallback, inactive future production templates (`backend/.env.production.example`, `frontend/.env.production.example`), and the Phase 21 documentation suite under [`docs/phase-21/`](docs/phase-21/LOCAL_SETUP_GUIDE.md).

---

### 18. Phase 20 — Complete Local System Development, Virudhunagar Prototype & Release Consolidation (`8d9e0f1a2b3c`)
- **Unified Branch Architecture & Localhost Infrastructure (`phase-20/complete-local-system-development`):** Integrates IELOE hub graph routing (`HubInventory`, `DispatchBatch`, Pickup OTP, failed-delivery RTO), role-based Agent Operations & Consignment Intelligence (`ConsignmentIntelligenceTabs`), and BI Analytics (`ReportsInsightsPage`) alongside local Docker Compose Postgres/Redis (`5432`/`6379`), Firebase Emulators (`firebase.json`), local Vite proxy (`127.0.0.1:8000`), and `scripts/local-dev.ps1`/`.sh` runners.
- **Complete Operational Domain Suite (`18` New Tables):** Adds Customer Address Book (`/customers/me/addresses`), Bulk CSV/Excel Parcel Booking (`/parcels/bulk/*`), Code128 + QR A4 & 4x6 Thermal PDF Labels (`/parcels/{tn}/label?format=a4|thermal`), Warehouse Rack/Bin Master & Non-Destructive Reconciliation (`/warehouse/*`), NDR Queue & Rescheduling (`/ndr/*`, `/reschedule*`), Post-Delivery Customer Returns preserving `ProofOfDelivery` (`/returns*`), Lost/Damaged Incidents & Claims (`/incidents*`), Weight Discrepancy Billing (`/weight-discrepancies*`), Support Tickets & Feedback (`/support/*`, `/feedback*`), SLA Policies & Breaches (`/sla/*`), Workforce Shifts/Leaves w/ Assignment Guards (`/workforce/*`), Vehicle Maintenance & Breakdown Replacement w/ Assignment Guards (`/fleet/*`), Idempotent Offline Agent Sync w/ Logout Cache Purge (`/agent-ops/offline-sync*`), Unified Control Tower (`/control-tower`), and Excel `.xlsx` BI Exports (`/analytics/exports`).
- **Phase 20 Documentation Suite:** See [`docs/phase-20/LOCAL_DEVELOPMENT_GUIDE.md`](docs/phase-20/LOCAL_DEVELOPMENT_GUIDE.md), [`SYSTEM_ARCHITECTURE.md`](docs/phase-20/SYSTEM_ARCHITECTURE.md), [`DATABASE_ARCHITECTURE.md`](docs/phase-20/DATABASE_ARCHITECTURE.md), [`API_DOCUMENTATION.md`](docs/phase-20/API_DOCUMENTATION.md), [`DEMO_ACCOUNT_GUIDE.md`](docs/phase-20/DEMO_ACCOUNT_GUIDE.md), [`FINAL_ACCEPTANCE_REPORT.md`](docs/phase-20/FINAL_ACCEPTANCE_REPORT.md), and [`KNOWN_LIMITATIONS.md`](docs/phase-20/KNOWN_LIMITATIONS.md).

#### Quick Local Prototype Startup (`Virudhunagar District`)

```powershell
# Windows PowerShell (migrate, seed Virudhunagar, then start backend & frontend)
.\scripts\local-dev.ps1 -Action migrate
.\scripts\local-dev.ps1 -Action seed
.\scripts\local-dev.ps1 -Action native-backend   # Terminal 1 (http://127.0.0.1:8000)
.\scripts\local-dev.ps1 -Action native-frontend  # Terminal 2 (http://127.0.0.1:5173)
```

```bash
# Linux / macOS / WSL
./scripts/local-dev.sh migrate
./scripts/local-dev.sh seed
./scripts/local-dev.sh native-backend   # Terminal 1
./scripts/local-dev.sh native-frontend  # Terminal 2

# Or full Docker Compose Virudhunagar stack
docker compose -f docker-compose.virudhunagar.yml up --build -d
```

- **Frontend:** `http://localhost:5173` (Vite dev) or `http://localhost:3000` (Docker Nginx)
- **Swagger UI:** `http://localhost:8000/docs` | **ReDoc:** `http://localhost:8000/redoc` | **OpenAPI JSON:** `http://localhost:8000/openapi.json`

### 17. Phase 17/20 — Intelligent End-to-End Logistics Orchestration Engine (IELOE)
- **Unified Hub Network Graph Routing (`phase-20/end-to-end-logistics-orchestration`, `7b8c9d0e1f2a`):** Adds `HubConnection`, `HubInventory`, `DispatchBatch`, `DispatchBatchItem`, `VehicleCapacityReservation`, versioned `ShipmentJourney` / `ShipmentLeg`, and HMAC-SHA256 `Parcel` Pickup OTP verification (`docs/PHASE_20_IELOE_ARCHITECTURE.md`).
- **Models A / B / C & Configurable 8-Hub Virudhunagar Network:** `graph_solvers.py` (`yens_k_shortest_paths`, schedule-aware `earliest_arrival_hub_route`, `pack_volumetric_ffd`, `select_best_fit_vehicle`) routes Virudhunagar corridor shipments across same-hub direct (skipping middle-mile), direct hub-to-hub, or earliest-arrival multi-hop legs (`Virudhunagar`, `Sivakasi`, `Rajapalayam`, `Sattur`, `Aruppukkottai`, `Srivilliputhur`, `Watrap`, `Tiruchuli`).
- **Hash Sortation, Volumetric FFD Consolidation, Multi-Stop Unload Guards & RTO:** `HubOrchestrationService`, `BatchConsolidationService`, `PickupOtpService`, and `ReverseLogisticsService` enforce QR load/receive custody scans, weight discrepancy audit exceptions without silently altering billing, premature downstream unload prevention, atomic best-fit vehicle/driver reservations, journey replanning preserving completed legs, Level-1 route insertion detour checks, and automatic Return-to-Origin (`RTO`) journeys.

### 16. Phase 19 — Zero-Cost Hybrid Cloud Integration (Render Free + Vercel Hobby + Neon PostgreSQL + Firebase Spark)
- **Zero-Cost Cloud Profile (`phase-19/hybrid-cloud-firebase-integration`, `deploy/backend-render`, `deploy/frontend-vercel`):** Targets ₹0/month academic evaluation within free-tier allowances across **Render Free** (`render.yaml`, `512 MB` RAM, dynamic `$PORT`, `--workers 1`, `/live` liveness + `/health` + `/ready`), **Vercel Hobby** (`frontend/vercel.json`, `45s` cold-start timeout, strictly idempotent retries, `ColdStartStatusBanner`), **Neon PostgreSQL Free** (`serverless_nullpool` + TLS + direct `DATABASE_MIGRATION_URL` via `backend/scripts/migrate.py`, Alembic head `6a7b8c9d0e1f`), **Firebase Spark** (`logflows-73798` Auth, ephemeral RTDB GPS sessions + rules, FCM Web Push, `FIREBASE_STORAGE_ENABLED=false`), and external local/Ubuntu background worker (`backend/scripts/run_worker.py` / `deploy/ubuntu/run_worker.sh`), with optional **Oracle Cloud Always Free** ARM64 Compose ([`deploy/oracle/docker-compose.oracle.yml`](deploy/oracle/docker-compose.oracle.yml)).
- **Startup RAM Optimization:** Deferred `scikit-learn`, `pandas`, `numpy`, `joblib`, and `ortools` imports inside ML and routing handlers — lowering `from app.main import app` Working Set from `283.11 MB` to **`140.36 MB`** (`-50.4%`) and post-`/health` to **`150.46 MB`** (`-52.7%`), leaving **`361.43 MB`** headroom under Render Free's `512 MB` limit.
- **Canonical Phase 19 & Deployment Docs:** See [`docs/REPOSITORY_MANAGEMENT.md`](docs/REPOSITORY_MANAGEMENT.md), [`docs/RENDER_DEPLOYMENT_GUIDE.md`](docs/RENDER_DEPLOYMENT_GUIDE.md), [`docs/VERCEL_DEPLOYMENT_GUIDE.md`](docs/VERCEL_DEPLOYMENT_GUIDE.md), [`docs/RENDER_DATABASE_MIGRATION.md`](docs/RENDER_DATABASE_MIGRATION.md), [`docs/RENDER_FIREBASE_INTEGRATION.md`](docs/RENDER_FIREBASE_INTEGRATION.md), [`docs/RENDER_EXTERNAL_WORKER_GUIDE.md`](docs/RENDER_EXTERNAL_WORKER_GUIDE.md), [`docs/RENDER_RESOURCE_BENCHMARK.md`](docs/RENDER_RESOURCE_BENCHMARK.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), [`CHANGELOG.md`](CHANGELOG.md), and [`SECURITY.md`](SECURITY.md).

### 15. Phase 18.2 — Virudhunagar Consolidation, UI/UX Redesign, Security Hardening & Scalability Verification
- **Governance & Safe Cleanup (`CONSOL-001`–`CONSOL-006`, `DATA-001`–`DATA-002`):** Audited 30 routers, 37 pages, 39 components, and datasets in [docs/PROJECT_AUDIT_REPORT.md](docs/PROJECT_AUDIT_REPORT.md); documented all Category C/D consolidation proposals safely as `AWAITING_APPROVAL` in [docs/FEATURE_CONSOLIDATION_DECISIONS.md](docs/FEATURE_CONSOLIDATION_DECISIONS.md) and [docs/DATA_CLEANUP_PLAN.md](docs/DATA_CLEANUP_PLAN.md).
- **UI/UX Brand & Customer Trust Refinement:** Centralized Midnight Black (`#030407`), Electric Cobalt Blue (`#1558C9`), and Acid Lime (`#D4FF24`) tokens in `frontend/src/styles/tokens.css`; fixed public footer claims/scope/support copy; added partner showcase, FAQ accordion, 6-step booking progress bar (`Sivakasi -> Sattur` Virudhunagar default), and district-aware dashboard titles.
- **Security Hardening & Performance Indexing (`5e6f7a8b9c0d`):** Added FastAPI HTTP security headers + auth/finance `Cache-Control: no-store` + non-leaky 500 handler + shared geospatial guard (`ensure_point_in_serviceable_region`); added composite district parcel indexes delivering **`18.37x`** faster `25k`-row district queries (`1.726 ms` p50), verified DR snapshot restore (`verify_backup_restore.py`), `240/240` backend pytest (`80.90%` cov), `80/80` Vitest, and `360px`–`1920px` Playwright checks ([docs/PHASE_18_2_VERIFICATION_REPORT.md](docs/PHASE_18_2_VERIFICATION_REPORT.md)).

### 14. Phase 18.1 — Virudhunagar District Prototype & Scalable Regional Architecture
- **Build for One District Today, Scale to All Districts Tomorrow:** Separates Country $\rightarrow$ State $\rightarrow$ District $\rightarrow$ Service Zone $\rightarrow$ Locality master tables (`GeoState`, `GeoDistrict`, `ServiceZone`, `GeoLocality`, `RegionActivationPolicy`, `OrganizationServiceRegion`, `BranchServiceArea`) from operational deployments, defaulting active scope to **Virudhunagar district (`TN`)** (`DEPLOYMENT_PROFILE=virudhunagar_prototype`, `ACTIVE_DISTRICTS=VIRUDHUNAGAR`, `ALLOW_INTER_DISTRICT_SHIPMENTS=false`, manual-first workflow).
- **Verified GeoJSON Polygon Serviceability & Full-Polyline Route Checks:** Replaces bounding-box approximations with deterministic ray-casting against verified OSM `EPSG:4326` `Polygon`/`MultiPolygon` district boundaries (`virudhunagar.geojson` `2,185` vertices; `madurai.geojson` `2,000` vertices ready for expansion), verifies all 11 Virudhunagar towns (`Virudhunagar`, `Sivakasi`, `Rajapalayam`, `Srivilliputhur`, `Sattur`, `Aruppukkottai`, `Kariapatti`, `Tiruchuli`, `Watrap`, `Vembakottai`, `Narikudi`), and validates every road polyline vertex to prefer district-contained routes.
- **Isolated Seeder, Compose Stack & Super Admin Expansion Controls:** Adds `python -m app.cli seed-region --profile virudhunagar_prototype` (`3` demo companies, `12` facilities, `60` employees, `36` vehicles, `50` customers, `150` shipments, strictly blocked in production), isolated `docker-compose.virudhunagar.yml` / `.env.virudhunagar.example`, public service availability checker (`/api/v1/regions/check-serviceability`), and Super Admin district activation / draining controls (`/api/v1/regions/districts/{code}/activate|deactivate`). See [docs/VIRUDHUNAGAR_PROTOTYPE_ARCHITECTURE.md](docs/VIRUDHUNAGAR_PROTOTYPE_ARCHITECTURE.md) and [docs/PHASE_18_1_VERIFICATION_REPORT.md](docs/PHASE_18_1_VERIFICATION_REPORT.md).

### 13. Phase 18 — Intelligent Billing, Dynamic Pricing, Digital Payments & Multi-Company Finance
- **Company-Scoped Versioned Tariffs & GST Engine:** `TariffPolicy` + immutable `TariffVersion` rate cards (`base_charge`, `per_km_rate`, `per_kg_rate`, volumetric divisor, local/interdistrict multipliers, fragile/remote/COD surcharges, discounts) and `TaxConfiguration` (GSTIN, HSN/SAC `996812`, intra-state `CGST + SGST` vs inter-state `IGST` vs `BILL_OF_SUPPLY`).
- **Decimal Precision & Persistent Quotations (`INR`):** Server-authoritative `Decimal` (`ROUND_HALF_UP`) calculation integrated with `OSRMAdapter` / `RoutingEngine` (`distance_is_estimated` explicitly flagged on fallback), volumetric/chargeable weight, and time-limited `Quotation` locking (`POST /api/v1/quotations/calculate`). Prepaid online quotation bookings hold auto-dispatch (`dispatch_held_for_payment=True`) until capture without ever auto-confirming physical pickup or delivery.
- **Replaceable Payment Adapters & Replay-Protected Webhooks:** `DemoPaymentProvider` (non-production sandbox only), `RazorpayPaymentProvider` (Orders API v1 + HMAC-SHA256 verification), `CashPaymentProvider`, and `CorporateCreditProvider` with circuit breakers (`PaymentProviderHealth`) and signed webhook deduplication (`POST /api/v1/payment-webhooks/{provider}` with unique `(provider, external_event_id)` + PostgreSQL `SELECT ... FOR UPDATE`).
- **Cash/COD Liability Isolation, Double-Entry Ledger, PDF GST Invoices & Maker-Checker Controls:** Separate `CashCollection` vs `CODCollection` (`2300 MERCHANT_COD_LIABILITIES` isolated from `4010 SHIPPING_REVENUE`), two-party `CashRemittance` & `ReconciliationRecord` discrepancy detection, append-only `JournalEntry`/`JournalLine` accounting, ReportLab GST Tax Invoice PDF export (`/api/v1/invoices/{id}/pdf`), maker-checker `Refund` + `CreditNote`, periodic `CompanySettlement` batches, and transport cost estimation (`docs/PHASE_18_ARCHITECTURE.md`).

### 12. Complete Manual-First Courier Workflow & Unified Development Credentials
- **Manual-First Default Mode (`LOGISTICS_WORKFLOW_MODE=manual`):** Newly booked parcels stay in manual review (`PENDING_REVIEW`) and manual pickup/last-mile/linehaul queues without automatic dispatch (`AUTO_PICKUP_ASSIGNMENT_ENABLED=false`, `AUTO_LAST_MILE_ASSIGNMENT_ENABLED=false`, `AUTO_VEHICLE_ALLOCATION_ENABLED=false`, `AUTO_BRANCH_SELECTION_ENABLED=false`), while keeping Route Optimization, Live Tracking, QR Custody, Notifications, and opt-in GPFD Auto-Dispatch ready whenever needed (`GET /api/v1/lifecycle/workflow-mode`).
- **Booking Review, Eligible Agents & Explicit Accept/Decline:** Branch managers inspect bookings (`GET /parcels/{tn}/branch-recommendations`, `POST /parcels/{tn}/review`), filter eligible staff by company/branch/district/city/availability/vehicle/radius (`GET /assignments/eligible-agents`), manually dispatch runs (`POST /assignments`), and monitor 12 live queues via the Manual Operations Center (`GET /lifecycle/operations-center`); assigned agents explicitly accept (`POST /lifecycle/assignments/{id}/accept`) or decline (`decline`) without unrequested auto-reassignment.
- **Linehaul Vehicle/Driver Allocation & Itemized Loading:** Managers manually allocate vehicles, drivers, seals, and departure times on `LinehaulManifest`, assigned drivers accept runs (`POST /linehaul/manifests/{id}/accept`), operators verify itemized loading scans (`/lifecycle/linehaul/manifests/{id}/verify-item-load`), and real company, branch, employee (`employee_code`), and vehicle registration identities render across APIs and UI (`backend/app/services/identity_enrichment.py`).
- **Unified Development Account Password (`Logi@123`):** All development baseline personas (`superadmin@logiflows.com`, `orgadmin@logiflows.com`, `manager.mumbai@logiflows.com`, `agent.rahul@logiflows.com`, `customer@example.com`), quick login presets, and local DB reset CLI (`python -m app.cli reset-demo-passwords --password Logi@123`, blocked in production) align on `Logi@123` (`docs/MANUAL_COURIER_LIFECYCLE.md`).

### 11. End-to-End Automated Courier Lifecycle, Two-Party Custody & Receiver OTP Security
- **15-Minute GPFD Auto-Dispatch & 4-Tier Escalations:** `DISPATCH_MAX_DURATION_SECONDS=900` (deadline anchored on request activation for scheduled pickups); on timeout or unavailability, closes dispatch atomically as `MANUAL_ASSIGNMENT_REQUIRED`, creates a deduplicated `OperationalException`, and delivers persistent `IN_APP` alerts (`dedup_key`) across Branch Manager, Branch Org Admin, Courier Org Admin, and Platform Super Admin (`/api/v1/notifications`).
- **Stage-Aware Driver/Agent Next-Action Workspace & Two-Party Handovers:** Unified next-action resolver (`/api/v1/lifecycle/agents/me/tasks`, `/parcels/{tn}/next-action`, `/parcels/{tn}/confirm-pickup`) preventing duplicate `CustodyScan` rows and auto-switching to `Deliver Parcel to Origin Branch`; two-party QR handovers (`/api/v1/lifecycle/handovers/*`) strictly block self-confirmation (`initiated_by_id != current_user.id`) at Origin Branch and Destination Branch collection.
- **Destination Sorting, Best-Fit Vehicle Allocation & Last-Mile Branch GPFD:** Origin-branch sorting queue (`/api/v1/lifecycle/sorting-queue`), Best-Fit Decreasing vehicle manifest allocation (`/api/v1/lifecycle/linehaul/auto-allocate`), itemized per-parcel QR load verification (`/verify-item-load`), and Destination-Branch-anchored `LAST_MILE` GPFD auto-dispatch upon arrival reconciliation (`AT_DESTINATION_BRANCH`).
- **Receiver Confirmation Portal, 6-Digit HMAC OTP & Signature Integrity:** Public high-entropy portal `/confirm-delivery/:token` with keyed `HMAC-SHA256` 6-digit OTP (`300s` TTL, max `5` attempts lockout, `30s` resend cooldown, zero staff OTP exposure), touchscreen/mouse/stylus signature canvas with SHA-256 `signature_hash`, atomic `ProofOfDelivery` + `CustodyScan(DELIVERY_CONFIRMATION)` + `DELIVERED` transition + replay guard (`HTTP 409`).
- **Ordinary-Customer Homepage & 9-Stage Tracking:** Plain-language `LandingPage` with 6-step overview and English/தமிழ் toggle, plus 9-stage customer progress bar on `PublicTrackingPage` (`docs/AUTOMATED_COURIER_LIFECYCLE.md`).

### 9. Tamil Nadu Route Optimization, Rapido Pickup & Multi-Leg Journeys (Phase 15)
- **Doorstep Pin & Geocoding:** Forward/reverse geocoding across all 38 Tamil Nadu districts (`/api/v1/locations/*`) with polygon validation and interactive map pins (`P` / `D`).
- **Rapido-Style Pickup Dispatch:** Expanding `2/5/10/20 km` radius search, `50/20/15/10/5` weighted scoring, 30s countdown offers with atomic concurrency lock (`uq_active_offer_parcel_type`), `75m` geofence check, QR verify auto-switch to Origin Branch, and pre-accept PII masking.
- **Multi-Alternative Road Routing & Multi-Leg Journeys:** Up to 3 diverse routes (`#2563EB` selected vs `#64748B` alternates), Dijkstra/A* inter-hub linehaul, local hub-bypass rule, auto last-mile assignment, and full documentation in `docs/`.

### 10. LogiFlows Global Limited — Centralized Multi-Company Administration & Security
- **Unified Multi-Company Control Without Context Switching:** Removes mandatory global Navbar company/branch selectors (`SUPER_ADMIN` manages all authorized companies, branches, hubs, employees, vehicles, shipments, users, and audit logs directly across unified pages while `ORG_ADMIN`, `BRANCH_MANAGER`, `DELIVERY_AGENT`, and `CUSTOMER` remain strictly tenant/branch-scoped server-side).
- **Server-Side Pagination & Cascading 38-District Filtering:** Centralized endpoints (`/api/v1/centralized/filter-options`, `/centralized/companies`, `/organizations`, `/customers`, `/branches`, `/hubs`, `/employees`, `/vehicles`, `/shipments`) with URL-synced cascading filters across company, all 38 Tamil Nadu districts, city, branch/hub, role, status, and search (`docs/MULTI_COMPANY_ECOSYSTEM.md`).
- **Complete Centralized CRUD, Safe Deletion & Agent Self-Optimization:** Full Create / Read / Update / Activate-Suspend / Safe-Delete & PII-Anonymization workflows across Companies, Branch Organizations, Branches, Branch Hubs, Employees, Vehicles, Customers, Users & Access, and Pre-Pickup Parcels (`PATCH /parcels/{tracking_number}` guarded before pickup), plus direct assigned-driver route optimization (`POST /routes/{id}/driver-optimize`) and full `AuditLog` persistence.
- **Individual Accounts, Invitations & Session Revocation:** Dedicated `/users-access` & `/audit-logs` consoles plus `/set-password` invitation workflow (`AccountInvitation`), `email_verified` & `last_login_at` tracking, password resets, and instant JWT invalidation via `tokens_valid_after`.
- **Dataset Normalization & Credential Security:** Idempotent `import-tn-ecosystem` CLI pipeline importing `2,238` TN companies, `2,238` demo branches, `8,952` 4-role employees, `2,238` scoped desk logins, `6` regional demo hubs, and `6,714` `DEMO-VEH-*` vehicles with Bcrypt password hashing (`docs/MULTI_COMPANY_ECOSYSTEM.md`).
- **Platform Governance, Partner Comparison & Analytics Speed:** Super Admin company onboarding (`VERIFICATION_PENDING` -> `ACTIVE`), partner agreements, continuous inter-company tracking (`/partner-network`), GST invoicing (`/billing-intelligence`), and batched `GROUP BY` dashboard analytics (`/api/v1/analytics/dashboard` optimized from `21.7s` / `2,300` rows to `101.3 ms` / `42` summary rows).

---

## 🚀 Key Features by Module

### 1. Role-Based Access Control (RBAC) & Authentication
- **5 Distinct Roles:** Super Admin, Organization Admin, Branch Manager, Delivery Agent, Customer.
- Cryptographically secure password hashing with Bcrypt ($12$ salt rounds).
- JWT access tokens (1 day) and refresh tokens (7 days) with automated token rotation.
- Pre-seeded 1-click demo login buttons for rapid persona evaluation.

### 2. Organization & Physical Branch Hub Management (Module A)
- Multi-tenant organization isolation.
- Regional hub management: branch codes, physical address, pincode, contact email/phone, operating status (`ACTIVE`, `INACTIVE`, `UNDER_MAINTENANCE`).
- Spatial coordinates (latitude / longitude) for map rendering.

### 3. Staff & Delivery Agent Management (Module B)
- Onboard branch managers, dispatchers, and field delivery agents.
- Real-time active workload counter and completed deliveries count per employee.

### 4. Customer Management (Module C)
- Customer registration portal with company name, GST registration, and default address book.
- Full consignment booking history with individual shipment tracking.

### 5. Consignment Booking & Volumetric Pricing Engine (Module D)
- Unique, collision-free tracking number format (`LF-YYYY-XXXXXX`).
- Dimensional volumetric weight calculation ($L \times W \times H / 5000$).
- Real-time pricing quotation based on chargeable weight, distance, and service speed (`STANDARD`, `EXPRESS`, `OVERNIGHT`, `SAME_DAY`).
- Official 4x6 / Letter PDF Shipping Label generation with QR codes using ReportLab.
- Safe cancellation workflow guarded strictly for `BOOKED` state shipments.

### 6. Delivery Fleet & Assignment Dispatch (Module E & Module H)
- Fleet registry: registration number, vehicle model, type (`BIKE`, `VAN`, `TRUCK`), and payload capacity in kg.
- Conflict-free parcel dispatch pairing parcels with delivery agents and vehicles.
- Status synchronization updating parcel lifecycle and vehicle availability.

### 7. Physical QR Custody & Real-Time Tracking (Module F & Module G)
- Base64 QR code generation per parcel for scanning with handheld scanners or mobile cameras.
- Six verified custody transitions:
  - `PICKUP_VERIFICATION` $\rightarrow$ `PICKED_UP`
  - `ORIGIN_INWARD` $\rightarrow$ `AT_ORIGIN_BRANCH`
  - `HUB_OUTWARD` $\rightarrow$ `IN_TRANSIT`
  - `DEST_INWARD` $\rightarrow$ `AT_DESTINATION_BRANCH`
  - `OUT_FOR_DELIVERY` $\rightarrow$ `OUT_FOR_DELIVERY`
  - `DELIVERY_CONFIRMATION` $\rightarrow$ `DELIVERED`
- Public sanitized tracking page with Leaflet.js / OpenStreetMap route rendering and chronological milestone history.

### 8. Analytics & CSV Export (Module I)
- Role-tailored dashboards with summary KPIs, status mix charts, and branch throughput rankings.
- 1-click filtered CSV export of parcel records.

---

## 👥 Pre-Seeded Local Development Demo Accounts (`ENVIRONMENT=development` Only)

> Shared development convenience credentials are strictly blocked when `ENVIRONMENT=production` (`init-prod-admin` provisions unique operator credentials in production).

| Role | Email | Development Password | Scope |
| :--- | :--- | :--- | :--- |
| **Super Admin** | `superadmin@logiflows.com` | `Logi@123` | Global System Control |
| **Org Admin** | `orgadmin@logiflows.com` | `Logi@123` | LogiFlows Global Logistics |
| **Branch Manager**| `manager.mumbai@logiflows.com` | `Logi@123` | Mumbai Sorting Hub |
| **Delivery Agent**| `agent.rahul@logiflows.com` | `Logi@123` | Mumbai Last-Mile Fleet |
| **Customer** | `customer@example.com` | `Logi@123` | Retail Consignments |

---

## 🛠️ Technology Stack

- **Frontend:** React 19, TypeScript, Vite 8, Tailwind CSS v4, React Router v7, TanStack Query, Axios, Leaflet.js with OpenStreetMap, Firebase JS SDK (`Vercel Hobby` target).
- **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.x, Pydantic v2, Alembic (`6a7b8c9d0e1f`), PyJWT, Bcrypt, ReportLab, QRCode, OSRM / OpenRouteService / OR-Tools (`Render Free` / `Docker` / optional `Oracle Cloud Always Free`).
- **Databases:** Neon PostgreSQL (`serverless_nullpool` + `DATABASE_MIGRATION_URL`) in staging/cloud; SQLite in-memory/file for isolated unit/E2E runs.
- **Firebase Spark (`logflows-73798`):** Firebase Authentication (`jwt`/`hybrid`/`firebase`), Realtime Database ephemeral GPS sessions (`asia-southeast1`), Firebase Cloud Messaging (`firebase-messaging-sw.js`), with Storage disabled (`FIREBASE_STORAGE_ENABLED=false`).
- **Testing & Quality:** Pytest (`246` passing / `1` Python 3.14-specific OR-Tools wheel limitation locally, `82.87%` coverage; full `ortools` runs on CI Python 3.12), Vitest & RTL (`83` tests across `19` files), Playwright, `oxlint` (`0` errors), `tsc -b`, `secret_scan.py` (`0` findings), `npm audit --audit-level=high` (`0` vulnerabilities).
- **Branch Strategy:** `main` (stable) · `phase-18.2/virudhunagar-platform-consolidation` (prototype baseline) · `phase-19/hybrid-cloud-firebase-integration` (active integration) · `deploy/backend-render` (Render) · `deploy/frontend-vercel` (Vercel).

---

## 💻 Local Development Setup

### 1. Backend Setup (Windows & Ubuntu)
```bash
cd backend
python -m venv venv

# Windows PowerShell
.\venv\Scripts\Activate.ps1
# Ubuntu / Linux
source venv/bin/activate

pip install -r requirements.txt
cp .env.example .env  # Configure local DATABASE_URL (Neon or Postgres) & SECRET_KEY
python scripts/migrate.py
python -m app.cli seed-region --profile virudhunagar_prototype
uvicorn app.main:app --reload --port 8000

# Optional external background worker (separate terminal)
python scripts/run_worker.py --interval 2.0
```
API Documentation (in non-production mode) is at `http://localhost:8000/docs`. Health endpoints: `/live` (liveness), `/health`, `/ready`.

### 2. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Web application will be live at `http://localhost:5173`.

---

## 🧪 Running Automated Tests

### Backend Unit & Integration Tests (Pytest)
```bash
cd backend
.\venv\Scripts\pytest -v --cov=app --cov-report=term-missing
```
*Current test suite: 202/202 tests passing (84.59% total coverage; auth, security, state machine, tenant isolation, Track & Custody atomicity, Tamil Nadu GIS, Dijkstra/A*/2-Opt/OR-Tools routing, multi-company ecosystem, GPFD dispatch, and staged pickup/navigation lifecycle).*

### Frontend Component Tests (Vitest)
```bash
cd frontend
npm test
```
*Current test suite: 63/63 tests passing across 13 test files.*

### End-to-End User Journeys (Playwright)
```bash
cd frontend
npx playwright test
```
*Verified Desktop Chrome Playwright suite: 28/28 tests passing (full 27-journey suite + multi-role automated lifecycle suite).*

### Security & Linter Verification
```bash
# Backend dependency audit
pip-audit -r backend/requirements.txt

# Frontend linter and typecheck
cd frontend
npm run lint
npx tsc -b
npm audit --audit-level=high
```

---

## ⚡ Intelligent Proximity-Based Fair Auto-Dispatch (GPFD)

LogiFlows includes a bounded-wave, concurrency-safe **Geospatial Proximity-Based Fair Dispatch (GPFD)** engine across Tamil Nadu:
- **Customer Booking Hook:** Booking a confirmed-location parcel inside an enabled organization enqueues an async `DispatchRequest` + `DispatchJob` without blocking checkout.
- **Geospatial + Operational Eligibility:** Expands search radius (`1 km → 2 km → 3 km → 5 km`) with agent `AVAILABLE` state, fresh GPS (`<= 60s`, accuracy `<= 50m`), TN boundaries, anomaly jump checks, workload caps, vehicle capacity, and partner isolation.
- **Weighted Scoring & Fairness:** Multi-criteria scoring (`0.40 ETA + 0.30 Workload + 0.20 Idle + 0.10 Fairness`) with batched OSRM `/table/v1/` (explicit `PROXIMITY_DEGRADED` fallback) and 6-level SHA-256 deterministic tie-breaking.
- **Real-Time SSE Offers & Atomic Finalization:** Mask-before-confirm PII protection, idempotent `ACCEPT` (`ACCEPTED_PENDING_CONFIRMATION`) & neutral `DECLINE`, wave finalization with savepoint fallback and `uq_active_parcel_assignment`, plus live customer & manager visibility.
- Full technical guide: [`docs/GPFD_AUTO_DISPATCH.md`](docs/GPFD_AUTO_DISPATCH.md).

---

## 🧭 Secure Pickup Confirmation, Destination Selection & Live Navigation

LogiFlows enforces explicit, stage-gated physical custody and embedded live navigation inside the Driver Desk:
- **Staged Pickup Confirmation:** Delivery agents advance explicitly from `Start Navigation to Sender` → `I Have Reached the Pickup Location` → `Scan Parcel QR` → `I Have Picked Up the Parcel` (blocking duplicate submissions with `409 Conflict` and blocking post-pickup cancellation with `409 Conflict`).
- **Automatic Next-Destination Selection:** Defaults collected shipments to **Next Destination: Origin Branch** (same-city parcels never bypass branches unless all direct-delivery policy, service, weight, coordinate, and vehicle gates pass), or routes to **Receiver Location** for last-mile/authorized direct deliveries and **Next Pickup** for multi-pickup batches (`/api/v1/lifecycle/agents/me/optimize-pickups`).
- **Explicit Transportation & Embedded Cockpit:** Agents acknowledge `Start Delivery to Branch` / `Start Delivery to Receiver` before transit begins, then operate inside the embedded dark navigation cockpit (`LiveNavigationPanel`) with Leaflet OSM controls (`Recenter Map`, `Follow Current Location`, `View Complete Route`), alternative road routes, turn-by-turn steps, GPS health checks, and automatic deviation rerouting.
- Lifecycle guide: [`docs/AUTOMATED_COURIER_LIFECYCLE.md`](docs/AUTOMATED_COURIER_LIFECYCLE.md).

```bash
# Run GPFD durable dispatch worker standalone
python -m app.cli run-dispatch-worker --interval 1.0

# Run GPFD vs 4-baseline Jain's Fairness benchmark
python -m app.cli benchmark-gpfd
```

---

## 🐳 Docker Compose Deployment

Run the complete production-grade stack with PostgreSQL 16, automated Alembic migration service, FastAPI, and Nginx frontend in containers:

```bash
docker compose up --build -d
```

Services will be accessible at:
- **Frontend Portal:** `http://localhost:5173` or `http://localhost:3000`
- **FastAPI OpenAPI Swagger:** `http://localhost:8000/docs`
- **PostgreSQL Database:** `localhost:5432`
- **N8N Automation:** `http://localhost:5678`


---

## Phase 16 — AI Delay Prediction, Intelligent ETA, Machine Learning & Predictive Logistics

Phase 16 introduces an offline-first, CPU-compatible, governed predictive logistics subsystem inside LogiFlows without altering the manual-first operational default (`LOGISTICS_WORKFLOW_MODE=manual`):

- **Governed ML Architecture & Registry (`backend/app/ml/`):** Dataset extraction (`real_operational`, `demo_directory`, `synthetic_simulation`), chronological shipment-grouped splits, anti-leakage PII/target guards, deterministic stage-aware baseline (`DETERMINISTIC_BASELINE_V1`), CPU-only scikit-learn model families (`HistGradientBoosting`, `RandomForest`, `Ridge`/`LogisticRegression`), SHA-256 + HMAC-SHA256 verified serialized artifacts (stored outside Git in `ML_ARTIFACT_DIR`), and active/rollback registry controls.
- **Database Schema (`alembic revision 1a2b3c4d5e6f`):** Added `ml_dataset_versions`, `ml_training_runs`, `ml_model_registry`, `ml_shipment_predictions`, `ml_stage_predictions`, `ml_delay_risk_alerts`, `ml_monitoring_snapshots`, and `ml_background_jobs`.
- **Predictive APIs & Async Worker (`/api/v1/ml/*`):** Status, model registry activation/rollback, training triggers, per-shipment predictions + prediction history + stage breakdown, explainable agent/vehicle/hub recommendations (non-mutating), delay-risk alert acknowledgment, network analytics, drift monitoring sweeps, and background job execution (`ml-train`, `ml-monitor` CLI commands + in-process `MLWorker`).
- **UI & Role-Based Workflows:** Dedicated `/ai-intelligence` predictive dashboard (overview KPIs, explainable delay-risk workbench, models & training console, drift monitoring), sanitized customer delivery window (`Estimated Delivery Window` + `eta_updated` SSE event) on `/tracking`, staff prediction insights on Parcel Detail, Driver Mode, and Assignments pages.
- **Detailed Documentation:** See `docs/ML_ARCHITECTURE.md`, `docs/ML_DATASET_GUIDE.md`, `docs/FEATURE_ENGINEERING.md`, `docs/ETA_PREDICTION_GUIDE.md`, `docs/DELAY_PREDICTION_GUIDE.md`, `docs/MODEL_TRAINING.md`, `docs/MODEL_REGISTRY.md`, `docs/MLOPS_GUIDE.md`, `docs/MODEL_EVALUATION.md`, and `docs/PHASE_16_VERIFICATION_REPORT.md`.

---

## Phase 17 — Reliable Real-Time Notifications, Workflow Automation & Scalability

Phase 17 upgrades LogiFlows into a fault-tolerant, horizontally scalable real-time courier and logistics platform while preserving the manual-first default (`LOGISTICS_WORKFLOW_MODE=manual`) and strict physical QR/OTP custody rules:

- **Standardized Domain Events & Transactional Outbox (`alembic revision 2b3c4d5e6f7a`):** Writes sanitized, schema-versioned (`1.0`) events inside every critical transaction (`DomainOutboxEvent`), processed post-commit by `PlatformWorker` (`SKIP LOCKED`, lease recovery, exponential jitter backoff, DLQ replay & retention cleanup).
- **Cross-Instance SSE & Centralized Bilingual Notifications:** Shares live events across FastAPI instances via Redis Pub/Sub + PostgreSQL `Last-Event-ID` replay (`STATE_RESYNC_REQUIRED`), closes DB sessions prior to streaming, and orchestrates EN/தமிழ் alerts (`Asia/Kolkata` IST timestamps), user preferences, circuit breakers, webhook delivery confirmation (`SENT` vs `DELIVERED`), and idempotency keys (`409` on payload conflict).
- **Horizontal Multi-Instance & n8n Blueprints:** Includes `docker-compose.multi.yml`, `deploy/nginx/nginx.multi.conf` (`least_conn` + SSE buffer bypass), and HMAC/replay-protected `deploy/n8n/*.json` workflow templates.
- **Measured Performance & Responsive Workspaces:** Batch query + `CacheService` single-flight optimization cut `GET /api/v1/branches/` median latency from `1410.90 ms` to `150.37 ms` (`40`-worker load throughput `13.15` -> `31.31 req/s`), alongside responsive `/notifications`, `/exceptions`, `/system-health`, and weak-network `useNetworkResilience` field queueing.
- **Detailed Documentation:** See `docs/PHASE_17_ARCHITECTURE_AUDIT.md`, `docs/EVENT_DRIVEN_ARCHITECTURE.md`, `docs/TRANSACTIONAL_OUTBOX_GUIDE.md`, `docs/BACKGROUND_WORKER_GUIDE.md`, `docs/NOTIFICATION_ARCHITECTURE.md`, `docs/NOTIFICATION_PROVIDER_SETUP.md`, `docs/N8N_WORKFLOW_GUIDE.md`, `docs/AUTOMATIC_DISPATCH_POLICY.md`, `docs/SCALABILITY_GUIDE.md`, `docs/PERFORMANCE_BENCHMARKS.md`, `docs/MOBILE_RESPONSIVENESS_GUIDE.md`, `docs/FAILURE_RECOVERY_GUIDE.md`, and `docs/PHASE_17_VERIFICATION_REPORT.md`.

---

## Clean Architecture, Tooling & Deployment Reference (Phase 19)

### Repository Structure Overview

```text
.
├── backend/
│   ├── alembic/                 # PostgreSQL schema migrations
│   ├── app/
│   │   ├── core/                # Config, security, logging, standardized exceptions.py
│   │   ├── routers/             # FastAPI HTTP routers (29 modules)
│   │   ├── schemas/             # Pydantic request/response contracts (16 modules)
│   │   ├── models/              # SQLAlchemy ORM models (28 modules)
│   │   ├── services/            # Business logic + analytics/, finance/, gpfd/, routing/
│   │   ├── ml/                  # Delay & ETA ML pipelines + models/
│   │   ├── integrations/        # Firebase Auth/RTDB/FCM & n8n adapters
│   │   └── tests/               # Pytest automated test suite (50 modules)
│   ├── scripts/                 # migrate.py, run_worker.py, secret_scan.py
│   ├── pyproject.toml           # Ruff lint/import config
│   └── pytest.ini               # Pytest settings
├── frontend/
│   ├── src/
│   │   ├── api/                 # client.ts, errors.ts, auth.ts, parcels.ts, routes.ts, dispatch.ts, platform.ts, regions.ts, index.ts barrel
│   │   ├── components/          # Reusable UI & map widgets (+ ui/)
│   │   ├── contexts/            # AuthContext, CompanyContext, ThemeContext
│   │   ├── pages/               # Route views (37 modules)
│   │   ├── routes/              # Role-protected AppRoutes
│   │   └── tests/               # Vitest + React Testing Library specs (20 modules)
│   └── .oxlintrc.json           # Frontend Oxlint rules
├── deploy/                      # Ubuntu worker, Oracle Compose, Nginx & n8n blueprints
├── render.yaml                  # Render Free FastAPI deployment blueprint
└── .prettierrc                  # Repository formatting defaults
```

### Standardized API Error Contract

All FastAPI HTTP (`StarletteHTTPException` / `HTTPException`), validation (`422`), and unexpected (`500`) responses flow through `backend/app/core/exceptions.py`, preserving `detail` while emitting `error_code` and `request_id` (plus `errors` on `422`). Frontend callers can read these uniformly with `formatApiError` and `getApiErrorCode` exported from `frontend/src/api/client.ts` (and `frontend/src/api`).

### Run, Lint, Test, Build & Deploy Commands

```bash
# Backend run (from repo root or backend/)
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

# Backend migrations & worker CLI
python backend/scripts/migrate.py
python backend/scripts/run_worker.py

# Backend verification & secret scan
python backend/scripts/secret_scan.py
cd backend && ENVIRONMENT=test python -m pytest -q --cov=app --cov-fail-under=80

# Frontend lint, typecheck, unit tests & production build
cd frontend && npm run lint && npx tsc -b && npm test && npm run build
```

- **Cloud Hosting:** Backend deploys via `render.yaml` (`deploy/backend-render`) connected to Neon PostgreSQL and Firebase Auth/RTDB/FCM (`docs/RENDER_DEPLOYMENT_GUIDE.md`); frontend deploys to Vercel (`deploy/frontend-vercel`, `docs/VERCEL_DEPLOYMENT_GUIDE.md`).
