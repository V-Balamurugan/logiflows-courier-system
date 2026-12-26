# LogiFlows Global Limited — Complete Manual-First Courier Workflow Specification

## 1. Overview & Workflow Mode Controls

LogiFlows Global Limited defaults to **Manual-First Operations Mode** (`LOGISTICS_WORKFLOW_MODE=manual`), allowing customers, branch operators, dispatchers, pickup agents, intercity linehaul drivers, and delivery agents to execute every operational step explicitly while preserving optional automation modules (`GPFD Auto-Dispatch`, Best-Fit Linehaul Helper, Route Optimization, Live Tracking, and Notifications).

### Configuration Flags (`backend/app/core/config.py`)

| Flag | Default | Description |
| :--- | :--- | :--- |
| `LOGISTICS_WORKFLOW_MODE` | `"manual"` | Active mode (`manual` vs `auto`) exposed at `GET /api/v1/lifecycle/workflow-mode` |
| `AUTO_PICKUP_ASSIGNMENT_ENABLED` | `False` | Keeps newly booked parcels in manual review & assignment queues by default |
| `AUTO_LAST_MILE_ASSIGNMENT_ENABLED` | `False` | Keeps destination-received parcels in manual last-mile queue by default |
| `AUTO_VEHICLE_ALLOCATION_ENABLED` | `False` | Keeps origin sorting & manifest vehicle allocation manual by default |
| `AUTO_BRANCH_SELECTION_ENABLED` | `False` | Requires operator confirmation of origin/destination branches & hubs |
| `ROUTE_OPTIMIZATION_ENABLED` | `True` | Preserves optimized turn-by-turn routing on pickup, linehaul, and delivery |
| `LIVE_TRACKING_ENABLED` | `True` | Preserves WebSocket/GPS live tracking and public tracking timeline |
| `QR_VERIFICATION_ENABLED` | `True` | Enforces physical QR custody checks across pickup, handover, sort, load, POD |
| `NOTIFICATIONS_ENABLED` | `True` | Delivers role-scoped in-app notifications (`NotificationService.send_in_app_to_user`) |

---

## 2. End-to-End 12-Stage Manual Workflow

```mermaid
flowchart LR
  Book["1. Customer Booking (BOOKED / PENDING_REVIEW)"] --> Review["2. Manager Review & Branch Plan Confirm"]
  Review --> Eligible["3. Eligible Agents Filter & Manual Pickup Assign"]
  Eligible -->|Agent Declines| Eligible
  Eligible -->|Agent Accepts| Pickup["4. Pickup Navigation -> Arrival -> QR Confirm Pickup"]
  Pickup --> Handover["5. Two-Party Origin Handover Receipt"]
  Handover --> Sort["6. Destination Sorting (SORTED)"]
  Sort --> Manifest["7. Manual Vehicle/Driver Allocation & Manifest"]
  Manifest --> LoadQR["8. Itemized Per-Parcel QR Load Verification"]
  LoadQR --> Linehaul["9. Driver Accept Run -> In-Transit Linehaul"]
  Linehaul --> Reconcile["10. Dest Hub Arrival & Inward Reconciliation"]
  Reconcile --> LastMile["11. Manual Last-Mile Assign -> Agent Accept & OFD"]
  LastMile --> POD["12. Receiver QR + 6-Digit OTP + Signature POD"]
```

---

## 3. Unified Development Password Policy

In non-production (`development` / `local`) environments:
- Baseline accounts (`superadmin@logiflows.com`, `orgadmin@logiflows.com`, `manager.mumbai@logiflows.com`, `agent.rahul@logiflows.com`, `customer@example.com`), demo seed services, case studies, TN company importer defaults, and `LoginPage` quick-access presets default to `Logi@123`.
- CLI helper: `python -m app.cli reset-demo-passwords --password Logi@123` (refuses execution when `ENVIRONMENT=production`).

---

## 4. Key Manual Workflow Endpoints

| Stage | Endpoint | Purpose |
| :--- | :--- | :--- |
| Mode Discovery | `GET /api/v1/lifecycle/workflow-mode` | Returns `logistics_workflow_mode`, `is_manual_mode`, and subsystem flags |
| Booking Recommendations | `GET /api/v1/parcels/{tracking_number}/branch-recommendations` | Company-scoped `recommended_origin_branches`, `recommended_dest_branches`, and `available_hubs` |
| Booking Review & Plan | `POST /api/v1/parcels/{tracking_number}/review` | `APPROVE`, `REQUEST_CORRECTION`, or `REJECT` with confirmed origin/dest branches & hubs |
| Eligible Agents Filter | `GET /api/v1/assignments/eligible-agents` | Filters agents by company, branch, district, city, role, availability, vehicle type, radius, search |
| Manual Assignment | `POST /api/v1/assignments` | Creates `PICKUP`, `LAST_MILE`, or `TRANSFER` assignment recording `assigned_by_id` |
| Agent Accept / Decline | `POST /api/v1/lifecycle/assignments/{id}/accept` / `/decline` | Explicit agent acceptance or pre-collection decline without auto-reassignment |
| Operations Center | `GET /api/v1/lifecycle/operations-center` | Live counts & queues across all 12 manual operational stages |
| Sorting & Linehaul | `POST /api/v1/lifecycle/parcels/{tn}/sort`, `POST /api/v1/linehaul/manifests`, `POST /api/v1/linehaul/manifests/{id}/accept`, `POST /api/v1/lifecycle/linehaul/manifests/{id}/verify-item-load` | Destination sorting, manual vehicle/driver manifest allocation, driver run acceptance, and itemized QR load scan |
| Identity Enrichment | `backend/app/services/identity_enrichment.py` | Displays real company name, branch name/code, employee full name + `employee_code`, and vehicle registration number across APIs & UI |
