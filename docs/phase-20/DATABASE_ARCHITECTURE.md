# LogiFlows Smart Parcel System — Database Architecture

**Alembic Head Revision:** `8d9e0f1a2b3c` (`phase20_complete_domain_models`)  
**Supported Engines:** PostgreSQL 16 (production / Docker) & SQLite (local fallback & automated pytest)

---

## 1. Phase 20 Domain Schema Diagram

```mermaid
erDiagram
    USERS ||--o{ CUSTOMER_ADDRESSES : "owns addresses"
    USERS ||--o{ EMPLOYEE_SHIFTS : "scheduled shifts"
    USERS ||--o{ EMPLOYEE_LEAVE_REQUESTS : "requests leave"
    USERS ||--o{ EMPLOYEE_ATTENDANCE : "checks in"
    USERS ||--o{ OFFLINE_SYNC_EVENTS : "queues offline"

    BRANCHES ||--o{ WAREHOUSE_STORAGE_LOCATIONS : "defines racks/bins"
    BRANCHES ||--o{ INVENTORY_RECONCILIATIONS : "audits cycle count"

    PARCELS ||--o{ RESCHEDULE_REQUESTS : "reschedules delivery"
    PARCELS ||--o{ RETURN_REQUESTS : "RTO or return"
    PARCELS ||--o{ SHIPMENT_INCIDENTS : "damage/loss report"
    SHIPMENT_INCIDENTS ||--o{ INCIDENT_CLAIMS : "compensation claim"
    PARCELS ||--o{ WEIGHT_DISCREPANCIES : "audit delta"
    PARCELS ||--o{ CUSTOMER_FEEDBACK : "post-delivery rating"
    PARCELS ||--o{ SLA_VIOLATIONS : "stage deadline breach"

    ORGANIZATIONS ||--o{ SLA_POLICIES : "configures SLAs"
    USERS ||--o{ SUPPORT_TICKETS : "opens ticket"
    SUPPORT_TICKETS ||--o{ SUPPORT_TICKET_MESSAGES : "thread replies"

    VEHICLES ||--o{ VEHICLE_MAINTENANCE_RECORDS : "service lock"
    VEHICLES ||--o{ VEHICLE_BREAKDOWN_REPORTS : "breakdown & replacement"

    BULK_BOOKING_JOBS ||--o{ BULK_BOOKING_ROWS : "CSV/XLSX rows"
```

---

## 2. Phase 20 Model Inventory

| Model File | Tables Added | Purpose |
|---|---|---|
| `backend/app/models/customer_ops.py` | `customer_addresses`, `return_requests`, `support_tickets`, `support_ticket_messages`, `customer_feedback` | Saved multi-address book, post-delivery reverse logistics preserving `ProofOfDelivery`, ticket threads w/ internal staff notes, unique per-parcel ratings |
| `backend/app/models/operations_extended.py` | `reschedule_requests`, `shipment_incidents`, `incident_claims`, `weight_discrepancies`, `warehouse_storage_locations`, `inventory_reconciliations`, `sla_policies`, `sla_violations`, `employee_shifts`, `employee_leave_requests`, `employee_attendance`, `vehicle_maintenance_records`, `vehicle_breakdown_reports`, `bulk_booking_jobs`, `bulk_booking_rows`, `offline_sync_events` | NDR rescheduling, incidents/claims w/ refund linkage, weight billing deltas, non-destructive warehouse reconciliation, SLA governance, leave/maintenance assignment guards, bulk upload preview/commit, idempotent offline queue |
| `backend/app/models/analytics_bi.py` | `kpi_threshold_configs`, `analytics_export_jobs` | Configurable KPI alert thresholds & persisted multi-format (`CSV`/`PDF`/`EXCEL`) export audit jobs |
| `backend/app/models/dispatch_network.py` | `hub_connections`, `hub_inventory`, `shipment_journeys`, `shipment_legs`, `delivery_attempts` | IELOE multi-hop hub routing topology, staged hub inventory, versioned shipment legs, delivery attempt tracking |

---

## 3. Financial & Custody Integrity Rules

- **Immutable Double-Entry Accounting:** `journal_entries` & `journal_lines` isolate `2300 MERCHANT_COD_LIABILITIES` from `4010 SHIPPING_REVENUE`.
- **Two-Party Remittances:** Agents submit `cash_remittances`; Branch Managers acknowledge receipts into `reconciliation_records` (`cash` & `COD` never mixed).
- **QR Hash Chain:** `custody_scans` signs sequential transfers with HMAC-verified payloads (`LFQR.<tracking>.<iat>.<exp>.<nonce>.<sig>`); non-destructive `inventory_reconciliations` never overwrite ledger custody.
