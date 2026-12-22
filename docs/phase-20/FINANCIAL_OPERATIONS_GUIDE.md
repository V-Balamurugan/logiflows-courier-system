# LogiFlows Smart Parcel System — Financial Operations Guide

**Backend:** `backend/app/services/finance/*`, `backend/app/routers/finance.py`, `backend/app/services/operations_extended_service.py`  
**Frontend:** `FinanceWorkspacePage.tsx`, `BillingAndIntelligencePage.tsx`, `AgentCashCodPanel.tsx`, `ExceptionsPage.tsx`

---

## 1. Pricing, GST Invoices & Double-Entry Ledger

- **Decimal Accuracy:** Volumetric weight ($L \times W \times H / 5000$), chargeable weight, tariff rates, and GST (`CGST + SGST` intra-state / `IGST` inter-state, SAC `996812`) compute in server-side `Decimal`.
- **Ledger Isolation:** `journal_entries` / `journal_lines` strictly separate `4010 SHIPPING_REVENUE` from `2300 MERCHANT_COD_LIABILITIES`.
- **PDF Tax Invoices:** Downloadable GST invoices via `/api/v1/invoices/{id}/pdf`.

## 2. COD Collections, Two-Party Remittances, Weight Discrepancies & Incident Claims

- **COD & Cash Remittance:** Agents log deliveries via `POST /cod/collections`, bundle end-of-shift deposits via `POST /cod/remittances`, and managers acknowledge physical cash via `POST /cod/remittances/{id}/acknowledge` (detecting exact matches vs variances in `reconciliation_records`).
- **Weight Discrepancy Billing (`weight_discrepancies`):** Verified pickup weight deltas create structured discrepancy records with `revised_charge_inr`, `charge_delta_inr`, customer dispute workflow (`/weight-discrepancies/{id}/dispute`), and manager approval/waiver (`/weight-discrepancies/{id}/review`) without silently altering original parcel invoices.
- **Incident Compensation & Maker-Checker Refunds:** Approved `IncidentClaim` payouts above threshold can link into sandbox `Refund` requests (`trigger_type="COMPENSATION"`) subject to maker-checker review (`POST /refunds/{id}/action`).
