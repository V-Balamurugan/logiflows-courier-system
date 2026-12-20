# LogiFlows Smart Parcel System — Phase 20 Feature Gap Analysis

**Date:** 2026-12-20  
**Scope:** Comparison of `phase-20/complete-local-system-development` (`0698272`), sibling branches (`4cf6fc4`, `4bd1f3f`), and full Phase 20.1–20.36 specifications.

---

## 1. Modules Present on Sibling Branches (Require Clean Merge Integration)

| Module / Capability | Source Branch | Key Artifacts | Integration Note |
|---|---|---|---|
| **IELOE Hub Topology, Hub Inventory, FFD Consolidation, Pickup OTP, Failed-Delivery RTO** | `phase-20/end-to-end-logistics-orchestration` -> `enhancement/agent-operations-consignment-intelligence` (`4cf6fc4`) | `hub_orchestration_service.py`, `batch_consolidation_service.py`, `pickup_otp_service.py`, `reverse_logistics_service.py`, `routers/orchestration.py`, migration `7b8c9d0e1f2a`, `IeloeHubBatchPanel.tsx`, `orchestration.ts` | Reconcile with `0698272` without regressing Firebase Customer Auth |
| **Role-Based Agent Operations & Consignment Intelligence** | `enhancement/agent-operations-consignment-intelligence` (`4cf6fc4`) | `agent_operations.py`, `agent_operations_service.py`, `consignment_intelligence_service.py`, `AgentPersonalOverview.tsx`, `AgentOffersAndAssignments.tsx`, `SupervisorOperationsView.tsx`, `ConsignmentIntelligenceTabs.tsx`, rebuilt `DriverModePage.tsx` | Wire `ConsignmentIntelligenceTabs.tsx` directly into `ParcelDetailPage.tsx` (currently unwired on `4cf6fc4`) |
| **BI Analytics, KPI Registry, Recommendations & Exports** | `phase-19/intelligent-business-analytics` (`4bd1f3f`) | `models/analytics_bi.py`, `services/analytics/*`, `routers/analytics.py`, `ReportsInsightsPage.tsx`, `analyticsApi` | Re-chain `6f7a8b9c0d1e` onto `6a7b8c9d0e1f`; keep `models/firebase.py` and `SystemHealthPage` worker improvements; extend `export_service.py` with Excel `.xlsx` |

---

## 2. Genuine Missing / Partial Capabilities Across All Branches

| Subphase | Gap Description | Missing Backend / DB | Missing Frontend |
|---|---|---|---|
| **20.2 Local Infra** | Vite proxy & Docker builds fall back to `logiflows-courier-system-1.onrender.com`; local Docker Postgres/Redis ports unexposed for native dev; no unified start/stop/seed scripts | `docker-compose*.yml` port mappings, local env templates, PowerShell/Bash dev scripts | `vite.config.ts` & `firebase.ts` local proxy alignment |
| **20.4 Regional Seed** | Seed omits `DELIVERY_FAILED`, rescheduled, returning/returned, damaged, lost parcel scenarios and missing-entity sample rows | Extended `virudhunagar_seed.py` scenario coverage | N/A |
| **20.6 Address Book** | Only single `default_pickup_address`/`default_delivery_address` on `CustomerProfile` | `customer_addresses` table + `/customers/me/addresses` CRUD | Multi-address selector in `BookParcelPage.tsx` & CRUD in `ProfilePage.tsx` |
| **20.9 Warehouse Mgmt** | `HubInventory` (`4cf6fc4`) tracks flat `staging_zone`/`sortation_bin` string without rack/bin master locations, physical cycle-count reconciliation, or parcel ageing reports | `warehouse_storage_locations`, `inventory_reconciliations`, `/warehouse/*` endpoints | Dedicated Warehouse Inventory Dashboard (ageing, bins, reconciliation) |
| **20.13 NDR & Rescheduling** | `DeliveryAttempt` exists, `/deliveries/{id}/fail` exists, but no `RescheduleRequest` table, configurable max-attempt policy, or structured customer/manager NDR workflow | `reschedule_requests` table, `/ndr/*` & `/reschedule/*` endpoints, max-attempt enforcement | NDR & Rescheduling Manager Dashboard + Customer reschedule dialog |
| **20.14 Reverse Logistics** | `reverse_logistics_service.py` (`c0a1113`) only handles failed-delivery RTO; no customer-initiated post-delivery Return Request approval/reverse-pickup workflow | `return_requests` table, `/returns/*` lifecycle endpoints preserving delivery history | Dedicated Return Management UI (Customer request + Manager approval + Agent reverse task) |
| **20.15 Incidents & Claims** | `OperationalException` exists without structured `ShipmentIncident` investigation lifecycle or `IncidentClaim` compensation approval | `shipment_incidents`, `incident_claims`, `/incidents/*` | Lost/Damaged Incidents, Investigations & Claims workflow |
| **20.16 Weight Discrepancy** | `pickup_verified_weight_kg` exists (`4cf6fc4`), but no discrepancy dispute, revised charge, or adjustment settlement record | `weight_discrepancies` table, `/weight-discrepancies/*` | Weight Discrepancy manager queue & customer dispute/payment view |
| **20.17 Labels & Bulk Booking** | Single `letter`-size QR PDF only; no linear barcode; no A4/thermal format option; no CSV/Excel bulk parcel booking | `bulk_booking_jobs`, `bulk_booking_rows`, updated `pdf_label.py` (A4 + Thermal 4x6 + Code128), `/parcels/bulk/*` | Format selector on label downloads + Bulk CSV/Excel Booking wizard |
| **20.19 Support & Feedback** | Completely missing across all branches | `support_tickets`, `support_ticket_messages`, `customer_feedback`, `/support/*`, `/feedback/*` | Customer Support Portal, Manager Ticket Queue, Post-delivery Rating/Feedback widget |
| **20.20 SLA Governance** | Only `estimated_sla_days` config exists; no `SLAPolicy`, stage deadlines, automatic breach logging, or compliance dashboard | `sla_policies`, `sla_violations`, `/sla/*`, worker check integration | SLA Monitoring & Breach Management page |
| **20.21 Workforce Shifts & Leaves** | Static strings on `User` + toggle on `AgentPresence`; no shift schedule, leave request/approval, attendance, or assignment guard | `employee_shifts`, `employee_leave_requests`, `employee_attendance`, `/workforce/*`, guard in `assignment_service` & `gpfd` | Shift Roster, Leave Request/Approval & Attendance views on `EmployeesPage` |
| **20.22 Vehicle Maintenance & Breakdown** | Only boolean `VehicleStatus.MAINTENANCE` toggle and basic `OperationalException` trip breakdown | `vehicle_maintenance_records`, `vehicle_breakdown_reports`, `/fleet/*` (maintenance guard + emergency replacement) | Maintenance schedule, service history & emergency vehicle replacement modal |
| **20.23 Offline Sync Backend** | Frontend `offlineQueue.ts` queues actions locally without dedicated backend sync ingestion endpoint or conflict table | `offline_sync_events`, `/agent-ops/offline-sync` batch processor & idempotency checks | Enhanced pending/synced/rejected/conflict inspection & logout cache purge |
| **20.25 Unified Control Tower** | Split across `DashboardPage`, `FleetLiveMapPage`, `ExceptionsPage`, `SystemHealthPage`, `agent_operations` | Aggregate control-tower endpoint / query reuse | Unified `ControlTowerPage.tsx` (`/control-tower`) |
| **20.27 Consignment Detail** | `ConsignmentIntelligenceTabs.tsx` (`4cf6fc4`) not wired into `ParcelDetailPage.tsx` and misses NDR/Returns/Incidents/Tickets/SLA/Weight panels | Included in `/parcels/{tn}/intelligence` enrichment | Full integrated `ParcelDetailPage.tsx` tabs |
| **20.29 Excel Exports** | `export_service.py` supports CSV + PDF only | `.xlsx` workbook exporter via `openpyxl` | Excel export button in `ReportsInsightsPage.tsx` |
