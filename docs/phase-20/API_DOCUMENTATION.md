# LogiFlows Smart Parcel System — API Documentation Summary

**Interactive Swagger UI:** `http://localhost:8000/docs`  
**ReDoc:** `http://localhost:8000/redoc`  
**OpenAPI JSON:** `http://localhost:8000/openapi.json`  
**Base Prefix:** `/api/v1`

---

## 1. Documentation & Health Endpoints

- `GET /live`, `GET /health`, `GET /ready` — Liveness, app/DB health, worker readiness.
- `GET /docs`, `GET /redoc`, `GET /openapi.json` — Enabled independently of `DEBUG` when `ENABLE_DOCS=true` (or non-production default).
- **Error Envelope (`backend/app/core/exceptions.py`):** All error responses include `detail`, `error_code`, and `request_id` (`errors` array on `422`).

---

## 2. Phase 20 New & Enhanced Endpoint Groups

| Domain | Endpoints | Auth Scope |
|---|---|---|
| Customer Address Book | `GET/POST /customers/me/addresses`, `PATCH/DELETE /customers/me/addresses/{id}` | Customer (own addresses) |
| Bulk Parcel Booking | `GET /parcels/bulk/template?format=csv\|xlsx`, `POST /parcels/bulk/preview`, `POST /parcels/bulk/{job_code}/commit`, `GET /parcels/bulk/jobs/{job_code}/labels?format=a4\|thermal` | Authenticated customer/staff |
| Shipping Labels & Intelligence | `GET /parcels/{tn}/label?format=a4\|thermal\|letter`, `GET /parcels/{tn}/intelligence` | Owner customer / tenant staff |
| Warehouse Inventory | `GET/POST /warehouse/locations`, `GET /warehouse/dashboard`, `POST /warehouse/reconcile`, `GET /warehouse/reconciliations` | Manager / Admin |
| NDR & Rescheduling | `GET /ndr/queue`, `POST /ndr/parcels/{tn}/action`, `POST/GET /reschedule`, `POST /reschedule/{id}/review` | Customer (request) / Manager+ (actions) |
| Reverse Logistics (Returns) | `POST/GET /returns`, `POST /returns/{return_code}/action` | Customer (request) / Staff+ (lifecycle) |
| Incidents & Claims | `POST/GET /incidents`, `POST /incidents/{code}/investigate`, `POST /incidents/{code}/claims`, `POST /incidents/claims/{code}/adjudicate` | Customer/Staff (report) / Manager/Admin (adjudicate) |
| Weight Discrepancies | `POST/GET /weight-discrepancies`, `POST /weight-discrepancies/{id}/dispute`, `POST /weight-discrepancies/{id}/review` | Staff / Customer / Manager+ |
| Support & Feedback | `POST/GET /support/tickets`, `GET /support/tickets/{code}`, `POST /support/tickets/{code}/messages`, `POST /support/tickets/{code}/status`, `POST/GET /feedback`, `POST /feedback/{id}/moderate` | Customer (own) / Staff+ |
| SLA Governance | `GET/PUT /sla/policies`, `POST /sla/evaluate`, `GET /sla/violations`, `POST /sla/violations/{id}/resolve`, `GET /sla/performance` | Manager / Admin |
| Workforce & Fleet | `GET/POST /workforce/shifts`, `GET/POST /workforce/leaves`, `POST /workforce/leaves/{id}/review`, `GET/POST /fleet/maintenance`, `POST /fleet/maintenance/{id}/status`, `GET/POST /fleet/breakdowns`, `POST /fleet/breakdowns/{id}/replace-vehicle` | Staff / Manager+ |
| Offline Sync & Control Tower | `POST /agent-ops/offline-sync`, `GET /agent-ops/offline-sync/history`, `GET /control-tower/summary` | Delivery Agent / Manager+ |
| BI Analytics & Exports | `GET /analytics/summary`, `GET /analytics/trends`, `POST /analytics/exports` (`CSV`, `PDF`, `EXCEL`), `GET /analytics/exports/{id}` | Manager / Admin |

---

## 3. Core Existing Lifecycles Preserved

All Phase 10–19 routers remain active under `/api/v1`: `/auth/*`, `/parcels/*`, `/pickups/*`, `/assignments/*`, `/lifecycle/*`, `/orchestration/*`, `/custody/*`, `/linehaul/*`, `/routes/*`, `/confirm-delivery/*`, `/payments/*`, `/quotations/*`, `/cod/*`, `/invoices/*`, `/refunds/*`, `/notifications/*`, `/ml/*`, `/regions/*`, `/centralized/*`.
