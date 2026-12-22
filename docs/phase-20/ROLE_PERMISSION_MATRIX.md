# LogiFlows Smart Parcel System — Role & Permission Matrix

**Enforced By:** `backend/app/dependencies/auth_deps.py`, service-layer org/branch scoping, `test_rbac_exhaustive_matrix.py`, and `test_tenant_isolation.py`.

| Capability / Module | SUPER_ADMIN | ORG_ADMIN | BRANCH_MANAGER | DELIVERY_AGENT | CUSTOMER |
|---|---|---|---|---|---|
| Regional Activation & Master Geo (`/regions/*`) | Full CRUD + Activate | Read / Org serviceability | Read only | Read only | Public check |
| Multi-Company CRUD (`/centralized/*`) | All orgs | Own org only | Own branch read | Denied (`403`) | Denied (`403`) |
| Control Tower (`/control-tower/summary`) | All orgs | Own org | Own branch | Denied (`403`) | Denied (`403`) |
| BI Reports & Exports (`/analytics/*`) | All orgs | Own org | Own branch | Denied (`403`) | Denied (`403`) |
| Book Parcel / Bulk CSV & XLSX / Address Book | Yes | Yes | Yes | Denied | Own parcels & addresses |
| Approve Parcel / Manual Assign / Auto-Dispatch | Yes | Own org | Own branch | Accept/Decline own offers only | Denied (`403`) |
| Warehouse Bins & Cycle-Count Reconciliation | All | Own org | Own branch | Read assigned staging | Denied (`403`) |
| Pickup / Transit / Delivery QR & OTP | Audit / Override | Own org ops | Two-party handover confirm | Assigned tasks + offline sync | Issue/receive OTPs |
| NDR Queue & Reschedule Review | All | Own org | Own branch | Log delivery fail | Request reschedule (own parcel) |
| Customer Returns (`/returns/*`) | Approve/Manage | Approve/Manage own org | Approve/Assign own org | Execute reverse pickup | Request return on own `DELIVERED` |
| Incidents & Claim Adjudication | Full + Adjudicate | Own org + Adjudicate | Investigate | Report incident | Report & submit claim (own parcel) |
| Support Tickets & Internal Notes | View all + Reply + Internal | Own org + Internal | Own org + Internal | Assigned context | View own + Public messages ONLY |
| SLA Policies & Breach Evaluation | Manage all | Own org | Evaluate & Resolve | View denied | Denied (`403`) |
| Workforce Shifts & Leaves | Approve/Manage | Approve own org | Approve branch leaves | Submit own leave / View own shift | Denied (`403`) |
| Vehicle Maintenance & Breakdown Replace | Full | Own org | Schedule + Replace vehicle | Report breakdown | Denied (`403`) |
| Finance, GST Invoices, Refunds & COD Remit | Full | Own org | Acknowledge cash/COD remittances | Collect COD + Submit remittance | Pay + View own invoices |

> Note: Support ticket endpoints strip `is_internal_note=True` messages whenever queried by a `CUSTOMER` (`SupportAndFeedbackService.get_ticket_detail`).
