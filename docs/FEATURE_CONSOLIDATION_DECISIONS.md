# LogiFlows Global Limited — Feature Consolidation Decision Register

**Policy Reference:** Phase 18.2 §4–§6 (Mandatory Owner Approval Before Removing Functionality)  
**Register Status:** All Category C proposals below are **AWAITING_APPROVAL**. Zero features, routes, services, or dependencies have been permanently deleted in Phase 18.2 without explicit owner confirmation.

---

## Summary Decision Register

| Decision ID | Feature Name | Evidence | Proposed Action | Impact | Risk | Owner Decision | Approval Status | Implementation Status | Verification Result | Rollback Reference |
|---|---|---|---|---|---|---|---|---|---|---|
| `CONSOL-001` | Tamil Nadu Statewide Logistics Explorer (`/tn-logistics`) | `frontend/src/pages/TamilNaduLogisticsPage.tsx` (`1,821` lines) | **HIDE** or **ARCHIVE** (Owner choice: KEEP / HIDE / DISABLE / ARCHIVE / REMOVE) | Removes statewide case-study playground from default Virudhunagar sidebar while keeping `/logistics-companies` & `/route-planner` intact | **Low** | Pending | `AWAITING_APPROVAL` | Not removed (kept accessible during consolidation) | Route & page remain compiled & tested | Re-add nav link in `Sidebar.tsx` / route in `AppRoutes.tsx` |
| `CONSOL-002` | Madurai–Chennai Phase 15 Case Study Benchmark Service | `backend/app/services/madurai_chennai_case_study.py`, `backend/app/cli.py:381-391`, `test_phase15_rapido_journeys_and_routes.py` | **ARCHIVE** outside runtime CLI | Eliminates legacy synthetic inter-district demo fixture unrelated to Virudhunagar prototype | **Low** | Pending | `AWAITING_APPROVAL` | Preserved in codebase | Tested in `test_phase15_rapido_journeys_and_routes.py` | Restore CLI subcommand from Git commit `54277fe` |
| `CONSOL-003` | Legacy Pickup Dispatch Engine (`/api/v1/pickup/*`) vs GPFD Dispatch (`/api/v1/dispatch/*`) | `backend/app/routers/pickup_dispatch.py`, `backend/app/services/pickup_assignment_service.py`, `frontend/src/components/RapidoPickupPanel.tsx` | **MERGE / DISABLE** legacy panel from `DriverModePage.tsx` in favor of unified GPFD + Manual Assignment | Eliminates dual agent pickup panels and redundant presence endpoints (`pickup_dispatch.py` vs `dispatch.py`) | **Medium** | Pending | `AWAITING_APPROVAL` | Both retained; GPFD prioritized visually | Tested in `test_phase15_rapido_journeys_and_routes.py` & `test_gpfd_auto_dispatch.py` | Re-enable `RapidoPickupPanel` import / router registration |
| `CONSOL-004` | Overlapping Route & Fleet Map Pages (`/routes`, `/live`) | `RoutesPage.tsx` (`2,221` lines) vs `RoutePlannerPage.tsx` (`644` lines); `FleetLiveMapPage.tsx` (`553` lines) vs `LiveTrackingPage.tsx` (`569` lines) | **MERGE / SIMPLIFY** into unified `/route-planner` & `/live-tracking` | Reduces duplicate Leaflet map pages and streamlines navigation in `Sidebar.tsx` | **Medium** | Pending | `AWAITING_APPROVAL` | Grouped cleanly in `Sidebar.tsx`; all 4 routes remain active | All 4 routes resolve in `AppRoutes.tsx` | Restore route entry or component link |
| `CONSOL-005` | Combined Finance & AI Page (`/billing-intelligence`) & Redundant Sub-pages (`/partner-network`, `/branch-organizations`) | `BillingAndIntelligencePage.tsx`, `PartnerNetworkPage.tsx`, `BranchOrganizationsPage.tsx` | **MERGE** `/billing-intelligence` into `/finance` + `/ai-intelligence`, **HIDE** duplicate org views | Removes redundant tab wrapper around `FinanceWorkspacePage.tsx` and clarifies Finance vs Intelligence vs Network navigation | **Low** | Pending | `AWAITING_APPROVAL` | Retained in `AppRoutes.tsx` | Verified in TypeScript build & Playwright | Re-expose route in `Sidebar.tsx` |
| `CONSOL-006` | Duplicate Pricing Calculation Path (`PricingEngine` vs `IntelligentPricingEngine`) | `backend/app/services/pricing_service.py`, `backend/app/services/parcel_service.py:136`, `backend/app/services/finance/pricing_engine.py` | **MERGE** fallback quotation calculation into `IntelligentPricingEngine` | Ensures single authoritative `Decimal` pricing formula even when no `quotation_id` is supplied | **Medium** | Pending | `AWAITING_APPROVAL` | Legacy `PricingEngine` kept intact as compatibility fallback | Tested across parcel booking tests | Revert fallback call in `parcel_service.py` |

---

## Detailed 17-Field Consolidation Proposals

### CONSOL-001 — Tamil Nadu Statewide Logistics Explorer (`TamilNaduLogisticsPage.tsx`)
1. **Feature name:** Tamil Nadu Logistics Explorer (`/tn-logistics`)
2. **Current purpose:** Interactive Phase 15 statewide demonstration explorer allowing directory browsing, coordinate verification, route comparison, and simulation across Tamil Nadu (`1,821` lines).
3. **Relevant frontend files:** `frontend/src/pages/TamilNaduLogisticsPage.tsx`, `frontend/src/routes/AppRoutes.tsx`, `frontend/src/components/Sidebar.tsx`, `frontend/src/components/Navbar.tsx`.
4. **Relevant backend files:** `backend/app/routers/logistics_companies.py`, `backend/app/services/tamil_nadu_company_service.py`, `backend/app/routers/geography.py`.
5. **Relevant API endpoints:** `GET /api/v1/logistics-companies/*`, `POST /api/v1/logistics-companies/routes/plan`, `POST /api/v1/logistics-companies/routes/simulate-dispatch`.
6. **Relevant database tables:** `logistics_companies`, `delivery_routes`, `route_revisions`.
7. **Background job dependencies:** None directly (reads persisted route/company tables).
8. **Existing test dependencies:** Referenced in legacy Phase 15 E2E checks; backend endpoints remain independently covered.
9. **Reason for considering removal:** In the Virudhunagar prototype (`DEPLOYMENT_PROFILE=virudhunagar_prototype`), statewide multi-district route playground UI creates operator confusion and duplicates `/logistics-companies` and `/route-planner`.
10. **Impact on other functionality:** Zero impact on Virudhunagar booking, manual assignment, GPFD dispatch, QR custody, or `/logistics-companies` company management when `/route-planner` and `/live-tracking` handle operational routing.
11. **Security implications:** Neutral (authenticated role access remains enforced on underlying APIs).
12. **Scalability implications:** Reduces frontend bundle size (`1,821`-line component) and operator UI surface area; future district rollout uses `/route-planner` and `/regions`.
13. **Recommended alternative:** Keep backend `logistics_companies` & `geography` APIs intact for future multi-district expansion, and **HIDE** `/tn-logistics` from the default Virudhunagar prototype sidebar (`CONSOL-001`).
14. **Data preservation requirements:** Preserve `logistics_companies` database records and reference GeoJSON assets untouched.
15. **Rollback procedure:** Restore sidebar entry in `frontend/src/components/Sidebar.tsx` and route entry in `frontend/src/routes/AppRoutes.tsx`.
16. **Risk classification:** **Low**.
17. **Recommendation:** **HIDE** from Virudhunagar prototype navigation (or **ARCHIVE** after evaluation).

> **Owner Approval Request:**  
> *"I identified Tamil Nadu Logistics Explorer (`/tn-logistics`, `TamilNaduLogisticsPage.tsx`) as potentially unnecessary for the Virudhunagar prototype navigation. Hiding or removing it may reduce operator confusion with `/route-planner` and shrink the UI surface while keeping backend company APIs intact. Do you approve **HIDE** or **REMOVE** it, or should I **KEEP**, **SIMPLIFY**, **MERGE**, **DISABLE**, or **ARCHIVE** it?"*

---

### CONSOL-002 — Madurai–Chennai Case Study Benchmark Service (`madurai_chennai_case_study.py`)
1. **Feature name:** Phase 15 Madurai–Chennai Synthetic Case Study (`run_madurai_chennai_case_study`)
2. **Current purpose:** Runs hardcoded Madurai-to-Chennai benchmark scenario (`LF-TN-CASESTUDY`) via CLI and Phase 15 test suite.
3. **Relevant frontend files:** None.
4. **Relevant backend files:** `backend/app/services/madurai_chennai_case_study.py`, `backend/app/cli.py` (lines 381–391).
5. **Relevant API endpoints:** None (CLI & test-only service).
6. **Relevant database tables:** Reads/seeds `organizations`, `branches`, `users`, `vehicles`, `parcels`, `delivery_routes` during benchmark execution.
7. **Background job dependencies:** None.
8. **Existing test dependencies:** `backend/app/tests/test_phase15_rapido_journeys_and_routes.py` imports `run_madurai_chennai_case_study` & `run_phase15_workload_benchmarks`.
9. **Reason for considering removal:** Hardcoded inter-district Madurai–Chennai synthetic study conflicts with the Virudhunagar prototype operational focus and is superseded by Phase 18.1 `seed-region` + `benchmark_phase18_1.py` / `benchmark_phase18_2.py`.
10. **Impact on other functionality:** Removing without updating `test_phase15_rapido_journeys_and_routes.py` would fail those legacy benchmark assertions; archiving keeps tests green while moving out of CLI operational commands.
11. **Security implications:** Eliminates another non-Virudhunagar demo data generator entrypoint from `cli.py`.
12. **Scalability implications:** Neutral; replaced by generic regional scalability benchmarks.
13. **Recommended alternative:** Move/tag under `backend/scripts/legacy/` or gate behind `DEPLOYMENT_PROFILE != "virudhunagar_prototype"`.
14. **Data preservation requirements:** No persistent tables owned; `LF-TN-CASESTUDY` benchmark outputs only in test DBs.
15. **Rollback procedure:** Restore module/CLI import from Git commit `54277fe`.
16. **Risk classification:** **Low**.
17. **Recommendation:** **ARCHIVE** outside runtime CLI (keep test coverage compatible).

> **Owner Approval Request:**  
> *"I identified `backend/app/services/madurai_chennai_case_study.py` as potentially unnecessary for the Virudhunagar prototype. Removing or archiving it from runtime CLI prevents legacy inter-district synthetic seeding outside Virudhunagar, though `test_phase15_rapido_journeys_and_routes.py` references it. Do you approve **ARCHIVE** or **REMOVE** it (updating test imports if removed), or should I **KEEP**, **DISABLE**, or **SIMPLIFY** it?"*

---

### CONSOL-003 — Legacy Pickup Dispatch Engine (`pickup_dispatch.py` & `RapidoPickupPanel.tsx`)
1. **Feature name:** Legacy Rapido-Style Pickup Offer Engine (`/api/v1/pickup/*`)
2. **Current purpose:** Earlier pickup broadcast/presence workflow (`pickup_dispatch.py`, `pickup_assignment_service.py`) rendered alongside the newer GPFD intelligent dispatch engine inside `DriverModePage.tsx`.
3. **Relevant frontend files:** `frontend/src/components/RapidoPickupPanel.tsx`, `frontend/src/pages/DriverModePage.tsx`, `frontend/src/api/` (`pickupApi`).
4. **Relevant backend files:** `backend/app/routers/pickup_dispatch.py`, `backend/app/services/pickup_assignment_service.py`.
5. **Relevant API endpoints:** `POST /api/v1/pickup/agents/availability`, `GET /api/v1/pickup/offers/nearby`, `POST /api/v1/pickup/offers/{id}/accept`.
6. **Relevant database tables:** `agent_presence`, `pickup_offers`, `pickup_requests`.
7. **Background job dependencies:** None directly in `PlatformWorker` (superseded by GPFD `DispatchJob`/`DispatchOffer`).
8. **Existing test dependencies:** `test_phase15_rapido_journeys_and_routes.py`.
9. **Reason for considering removal:** Having two competing automatic pickup offer engines (`/pickup/*` and GPFD `/dispatch/*`) confuses delivery agents on `DriverModePage.tsx` and duplicates geospatial presence updates.
10. **Impact on other functionality:** Removing backend endpoints before deprecating clients would break Phase 15 regression tests; disabling legacy UI panel on `DriverModePage` simplifies agent UX safely.
11. **Security implications:** Reducing redundant presence/offer mutation endpoints lowers attack surface for concurrent offer acceptance races.
12. **Scalability implications:** Consolidates all presence & offer reads/writes on indexed GPFD tables and outbox events.
13. **Recommended alternative:** Consolidate UI strictly on `GpfdAgentDispatchPanel` when auto-dispatch is active, and deprecate `/api/v1/pickup/*` once Phase 15 tests are migrated to `/api/v1/dispatch/*`.
14. **Data preservation requirements:** Preserve `pickup_requests` / `pickup_offers` tables in PostgreSQL history.
15. **Rollback procedure:** Re-mount `RapidoPickupPanel` in `DriverModePage.tsx` and retain router include in `main.py`.
16. **Risk classification:** **Medium**.
17. **Recommendation:** **MERGE** UI onto GPFD + **DISABLE** legacy UI panel while keeping backend compatibility endpoints until Phase 19 cleanup.

> **Owner Approval Request:**  
> *"I identified the legacy `/api/v1/pickup/*` dispatch endpoints and `RapidoPickupPanel.tsx` as redundant with the GPFD `/api/v1/dispatch/*` engine in `DriverModePage.tsx`. Removing or merging them eliminates dual pickup queues for agents while requiring Phase 15 test migration if backend routes are removed. Do you approve **MERGE / DISABLE** (or **REMOVE**), or should I **KEEP** or **HIDE** it?"*

---

### CONSOL-004 — Overlapping Route & Live Fleet Pages (`RoutesPage.tsx` & `FleetLiveMapPage.tsx`)
1. **Feature name:** Legacy `RoutesPage` (`/routes`) & `FleetLiveMapPage` (`/live`)
2. **Current purpose:** Route creation/dispatch management (`/routes`, `2,221` lines) and live fleet map (`/live`, `553` lines) parallel to `/route-planner` (`RoutePlannerPage.tsx`) and `/live-tracking` (`LiveTrackingPage.tsx`).
3. **Relevant frontend files:** `frontend/src/pages/RoutesPage.tsx`, `frontend/src/pages/FleetLiveMapPage.tsx`, `frontend/src/routes/AppRoutes.tsx`, `frontend/src/components/Sidebar.tsx`.
4. **Relevant backend files:** Shares `/api/v1/routes/*` endpoints in `backend/app/routers/routes.py` (zero backend duplication).
5. **Relevant API endpoints:** `GET/POST /api/v1/routes/*`, `GET /api/v1/routes/live/fleet`.
6. **Relevant database tables:** `delivery_routes`, `route_stops`, `route_revisions`, `driver_locations`.
7. **Background job dependencies:** None.
8. **Existing test dependencies:** `frontend/e2e/journeys.spec.ts` / unit route checks referencing `/routes` or `/live`.
9. **Reason for considering removal:** Maintaining two separate route pages and two separate live map pages fragments navigation and UX styling.
10. **Impact on other functionality:** `RoutesPage` contains stop-import/manifest CSV upload features not yet duplicated inside `RoutePlannerPage`; merging ensures zero loss of stop import capability.
11. **Security implications:** None (same backend endpoints and RBAC guards).
12. **Scalability implications:** Improves frontend maintainability and reduces redundant Leaflet map bundles.
13. **Recommended alternative:** **MERGE** stop-planner + route optimization tabs into `/route-planner`, and live alerts + telemetry into `/live-tracking`, keeping `/routes` & `/live` as redirect aliases.
14. **Data preservation requirements:** None (frontend-only view consolidation).
15. **Rollback procedure:** Restore distinct routes & sidebar entries in `Sidebar.tsx`.
16. **Risk classification:** **Medium**.
17. **Recommendation:** **MERGE** into unified `/route-planner` & `/live-tracking` after owner sign-off.

> **Owner Approval Request:**  
> *"I identified overlapping route (`/routes` vs `/route-planner`) and live fleet (`/live` vs `/live-tracking`) frontend pages. Merging them reduces duplicate map code and navigation clutter, provided CSV stop import from `RoutesPage` is carried into the merged route workspace. Do you approve **MERGE**, or should I **KEEP**, **SIMPLIFY**, **HIDE**, or **REMOVE** them?"*

---

### CONSOL-005 — Redundant Wrapper & Organization Views (`/billing-intelligence`, `/partner-network`, `/branch-organizations`)
1. **Feature name:** Overlapping Finance Wrapper & Partner Network Sub-pages
2. **Current purpose:** `BillingAndIntelligencePage.tsx` wraps `<FinanceWorkspacePage />` with AI/notifications tabs; `PartnerNetworkPage.tsx` & `BranchOrganizationsPage.tsx` repeat org/branch lists managed on `/logistics-companies` & `/branches`.
3. **Relevant frontend files:** `frontend/src/pages/BillingAndIntelligencePage.tsx`, `PartnerNetworkPage.tsx`, `BranchOrganizationsPage.tsx`.
4. **Relevant backend files:** `ecosystem.py`, `finance.py`, `branches.py`, `organizations.py`.
5. **Relevant API endpoints:** `/api/v1/ecosystem/*`, `/api/v1/finance/*`, `/api/v1/branches/*`.
6. **Relevant database tables:** `organizations`, `branches`, `invoices`, `partner_settlements`.
7. **Background job dependencies:** None.
8. **Existing test dependencies:** Direct route references in `AppRoutes.tsx`.
9. **Reason for considering removal:** Duplicate sidebar destinations overload operators with 20+ menu items and split finance workflows between `/finance` and `/billing-intelligence`.
10. **Impact on other functionality:** Keeping `/finance` and `/ai-intelligence` cleanly separated in the sidebar avoids wrapper duplication while preserving API compatibility.
11. **Security implications:** Fewer duplicated financial action surfaces reduces UI authorization drift risk.
12. **Scalability implications:** Cleaner multi-tenant navigation hierarchy for district scaling.
13. **Recommended alternative:** **HIDE** redundant entries from default `Sidebar.tsx` (`Billing & AI` wrapper, standalone `Partner Network`, standalone `Branch Orgs`) or **MERGE** legacy ecosystem integrations tab cleanly into `FinanceWorkspacePage.tsx` / `LogisticsCompaniesPage.tsx`.
14. **Data preservation requirements:** All DB records retained untouched.
15. **Rollback procedure:** Re-add links in `Sidebar.tsx`.
16. **Risk classification:** **Low**.
17. **Recommendation:** **MERGE / HIDE** from default navigation after owner approval.

> **Owner Approval Request:**  
> *"I identified `BillingAndIntelligencePage.tsx` (`/billing-intelligence`), `PartnerNetworkPage.tsx`, and `BranchOrganizationsPage.tsx` as overlapping with `/finance`, `/ai-intelligence`, `/logistics-companies`, and `/branches`. Merging or hiding these redundant pages streamlines navigation with zero data loss. Do you approve **MERGE** or **HIDE**, or should I **KEEP**, **SIMPLIFY**, or **REMOVE** them?"*

---

### CONSOL-006 — Legacy Static Pricing Engine Fallback (`pricing_service.py`)
1. **Feature name:** Legacy Fixed-Rate `PricingEngine` (`pricing_service.py`)
2. **Current purpose:** Hardcoded fallback tariff (`₹50 base + ₹25/kg`) used inside `ParcelService.create_parcel` when a customer books directly without a persistent `Quotation` from `IntelligentPricingEngine`.
3. **Relevant frontend files:** `BookParcelPage.tsx`, `LandingPage.tsx`.
4. **Relevant backend files:** `backend/app/services/pricing_service.py`, `backend/app/services/parcel_service.py:136`.
5. **Relevant API endpoints:** `POST /api/v1/parcels/quote`, `POST /api/v1/parcels/`.
6. **Relevant database tables:** `quotations`, `tariff_versions`, `tax_configurations`, `parcels`.
7. **Background job dependencies:** None.
8. **Existing test dependencies:** `test_complete_crud_and_lifecycle.py` and Phase 1–14 booking unit tests rely on `/parcels/quote` without pre-seeded tariffs in bare test DBs.
9. **Reason for considering removal:** Having two calculation formulas (`PricingEngine` ignoring distance vs `IntelligentPricingEngine` using distance + DB tariff version) can create quote vs booking discrepancies if tariffs change.
10. **Impact on other functionality:** Direct parcel creation tests that don't seed `TariffVersion` rely on the fallback when `quotation_id` is omitted.
11. **Security implications:** Authoritative financial calculation should always run server-side through one auditable engine.
12. **Scalability implications:** Supports company-specific district & distance tariffs uniformly.
13. **Recommended alternative:** **MERGE** fallback into `IntelligentPricingEngine` so unquoted bookings auto-resolve the organization's active `TariffVersion` (falling back to deterministic default only if no tariff row exists).
14. **Data preservation requirements:** Keep historical `quotations` & `parcels` financial fields immutable.
15. **Rollback procedure:** Restore `PricingEngine.calculate_quote` call in `parcel_service.py`.
16. **Risk classification:** **Medium**.
17. **Recommendation:** **MERGE** fallback path into `IntelligentPricingEngine` after owner approval.

> **Owner Approval Request:**  
> *"I identified legacy `PricingEngine` (`backend/app/services/pricing_service.py`) as duplicating Phase 18 `IntelligentPricingEngine` when bookings omit a `quotation_id`. Merging it into `IntelligentPricingEngine` unifies company tariff & GST calculation while keeping test compatibility if default fallback behavior is preserved. Do you approve **MERGE**, or should I **KEEP** or **SIMPLIFY** it?"*
