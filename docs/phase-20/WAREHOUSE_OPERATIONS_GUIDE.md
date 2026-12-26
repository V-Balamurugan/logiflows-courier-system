# LogiFlows Smart Parcel System — Warehouse Operations & Inventory Guide

**Backend:** `WarehouseInventoryService` (`/api/v1/warehouse/*`) + `HubOrchestrationService` (`/api/v1/orchestration/hubs/*`)  
**Frontend:** `frontend/src/pages/WarehouseOperationsPage.tsx` (`/warehouse`)

---

## 1. Storage Hierarchy & Rack/Bin Master (`warehouse_storage_locations`)

- Branches define physical `ZONE` / `RACK` / `BIN` storage slots with destination branch codes and capacity (`max_parcels`).
- Hash sortation (`/lifecycle/parcels/{tn}/sort`) assigns parcels deterministically to destination-grouped bays and updates `HubInventory` (`INBOUND_STAGING`, `SORTED_BAY`, `HOLD_STORAGE`).

## 2. Ageing Alerts & Non-Destructive Cycle-Count Reconciliation

- **Warehouse Dashboard (`GET /api/v1/warehouse/dashboard`):** Aggregates staged parcels, bay utilization, hold shipments, and **Ageing Alerts** highlighting parcels stuck >24 hours in staging.
- **Physical Audit (`POST /api/v1/warehouse/reconcile`):** Compares physically scanned tracking numbers against expected `HubInventory` / staged parcels at a branch, computing `matched_count`, `missing_tracking_numbers`, and `unexpected_tracking_numbers` into `inventory_reconciliations`.
- **Non-Destructive Guarantee:** Reconciliation never fabricates fake `CustodyScan` entries or silently mutates parcel status; discrepancies remain visible for manager investigation or incident creation.
