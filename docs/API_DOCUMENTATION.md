# LogiFlows REST API Documentation Summary

**Interactive Swagger UI:** `http://localhost:8000/docs` · **API Prefix:** `/api/v1`

---

## Primary Endpoint Groups

| Group | Key Endpoints |
|---|---|
| **Auth** | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `PUT /auth/change-password` |
| **Organizations & Context** | `GET /organizations/authorized`, `POST /organizations/register`, `GET /organizations/my-org`, `GET /organizations/{id}/dashboard` |
| **TN Master Companies** | `GET /tn-companies/stats`, `GET /tn-companies`, `GET /tn-companies/clusters`, `GET /tn-companies/map-points`, `POST /tn-companies/route-optimize`, `POST /tn-companies/simulate-dispatch`, `POST /tn-companies/import?dry_run=true|false` |
| **Branches & Hubs** | `GET/POST /branches`, `GET /branches/hubs`, `GET /branches/{id}/details`, `POST /branches/{id}/assign-hub`, `GET /branches/{id}/suggest-hub` |
| **Employees & Fleet** | `GET/POST /employees`, `POST /employees/{id}/invite`, `GET/POST /vehicles`, `POST /vehicles/{id}/assign-driver`, `PATCH /vehicles/{id}/maintenance` |
| **Parcels & Custody** | `POST /parcels/quote`, `GET/POST /parcels`, `GET /parcels/{tracking}`, `POST /parcels/{tracking}/cancel`, `POST /custody/scan`, `GET /custody/{tracking}/verify-chain`, `GET /custody/audit-logs` |
| **Linehaul** | `GET/POST /linehaul/bags`, `POST /linehaul/bags/{id}/seal|debag`, `GET/POST /linehaul/manifests`, `POST /linehaul/manifests/{id}/dispatch|arrive|reconcile`, `GET/POST /linehaul/discrepancies` |
| **Route Optimization & Live GPS** | `POST /routes/preview`, `GET/POST /routes`, `GET /routes/corridor-shortest-path`, `POST /routes/multi-vehicle-plan`, `POST /routes/{id}/dispatch|start|reoptimize|cancel`, `POST /routes/{id}/telemetry`, `POST /routes/{id}/stops/{stop_id}/pod`, `GET /routes/{id}/events` |
| **Public Tracking & Analytics** | `GET /tracking/public/{tracking}`, `GET /tracking/live/{tracking}`, `GET /analytics/dashboard`, `GET /analytics/export/csv` |
