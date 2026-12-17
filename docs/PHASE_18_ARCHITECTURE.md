# Phase 18 Architecture — Intelligent Billing, Dynamic Pricing, Digital Payments & Multi-Company Financial Management

## 1. Architectural Overview
Phase 18 extends the centralized LogiFlows Global Limited modular monolith (`FastAPI` + `SQLAlchemy 2.x` + `PostgreSQL 16`) with end-to-end financial management integrated directly into booking, parcel custody, branch receiving, linehaul manifests, and analytics.

### Monetary Representation & Decimal Policy
- All monetary columns use SQL `NUMERIC(12, 2)` and rates use `NUMERIC(10, 2)` / `NUMERIC(6, 3)`.
- All arithmetic in `backend/app/services/finance/` uses Python `Decimal` with `ROUND_HALF_UP`.
- Default currency is `INR`. Floating-point arithmetic is never authoritative for invoices, ledger postings, refunds, or settlements.

## 2. Core Modules (`backend/app/services/finance/`)
1. **Tariff & Tax Management (`tariff_service.py`):**
   - `TariffPolicy` + versioned `TariffVersion` tables guarantee historical rate immutability when rates change.
   - `TaxConfiguration` captures per-organization legal entity info, GST registration status, GSTIN, place-of-supply rules, HSN/SAC (`996812`), CGST/SGST vs IGST rates, and tax-exempt categories.
2. **Dynamic Pricing Engine & Quotations (`pricing_engine.py`):**
   - Computes volumetric weight `(L * W * H) / divisor` and `chargeable_weight = max(actual, volumetric)`.
   - Integrates with `RoutingEngine` / `OSRMAdapter` for verified road distance, explicitly flagging estimated local fallback distances (`distance_is_estimated=True`).
   - Persists expiring `Quotation` + `QuotationLineItem` records; booking locks the server-calculated price atomically and rejects frontend price tampering or expired quotations.
3. **Payment Adapters & State Machine (`payment_adapters.py`, `payment_gateway_service.py`):**
   - Replaceable adapters: `DemoPaymentProvider` (sandbox only; strictly disabled in production), `RazorpayPaymentProvider` (official Orders API & HMAC-SHA256 signature contracts), `CashPaymentProvider`, and `CorporateCreditProvider`.
   - Separate payment state machine: `CREATED -> PENDING | AUTHORIZED -> CAPTURED -> PARTIALLY_REFUNDED | REFUNDED | FAILED | EXPIRED | CANCELLED`.
   - PostgreSQL `SELECT ... FOR UPDATE` + `PaymentProviderEvent` unique `(provider, external_event_id)` + HMAC signature verification prevent duplicate capture across concurrent webhooks.
   - Prepaid online quotation bookings set `dispatch_held_for_payment=True` until payment captures; payment confirmation never auto-confirms physical pickup or delivery.
4. **Cash & Merchant COD (`cash_cod_service.py`):**
   - `CashCollection` tracks courier shipping fees at pickup/delivery.
   - `CODCollection` tracks merchant COD goods values separately from shipping charges.
   - `CashRemittance` enforces two-party courier-to-branch acknowledgement with automatic `ReconciliationRecord` discrepancy creation when variances occur.
5. **Double-Entry Ledger (`ledger_service.py`):**
   - Append-only `JournalEntry` + `JournalLine` enforcing strict `sum(DEBIT) == sum(CREDIT)` per entry.
   - Standard chart of accounts isolates `2300 MERCHANT_COD_LIABILITIES` from `4010 SHIPPING_REVENUE` and `2100 GST_TAX_PAYABLE`.
   - Corrections occur exclusively via compensating reversal entries (`reverse_journal_entry`).
6. **GST Tax Invoices, PDF & Credit Notes (`invoice_service.py`):**
   - Extends the single `invoices` table with GST breakdown (`TAX_INVOICE` vs `BILL_OF_SUPPLY`), `InvoiceLineItem`, `CreditNote`, and ReportLab PDF export (`/api/v1/invoices/{id}/pdf`).
7. **Refunds, Settlements, Expenses & Analytics (`refund_service.py`, `settlement_reconciliation_service.py`, `expense_profitability_service.py`, `finance_analytics_service.py`):**
   - Maker-checker enforcement on high-value/manual refunds (`REFUND_MAKER_CHECKER_THRESHOLD_INR`) and company settlements (`SETTLEMENT_MAKER_CHECKER_REQUIRED`).
   - Excess refund prevention locked against remaining `(captured_amount - refunded_amount)`.
   - Operational expenses with receipt MIME validation separated cleanly from non-authoritative fuel/EV transport cost estimates.
   - SQL-aggregated overview endpoint with read-only TTL caching (`CacheService`).

## 3. Event-Driven Integration (Phase 17 Outbox & PlatformWorker)
- Standardized financial events emitted inside operational DB transactions (`DomainOutboxEvent`): `QUOTATION_ACCEPTED`, `PAYMENT_CAPTURED`, `PAYMENT_FAILED`, `CASH_COLLECTED`, `COD_COLLECTED`, `COD_REMITTED`, `INVOICE_GENERATED`, `REFUND_REQUESTED`, `REFUND_COMPLETED`, `COMPANY_SETTLEMENT_CREATED`, `COMPANY_SETTLEMENT_SETTLED`, `RECONCILIATION_DISCREPANCY`, `EXPENSE_RECORDED`.
- Bilingual EN/TA templates in `notification_templates.py` & `notification_hub.py`.
- `PlatformWorker` processes `FINANCE_REMINDERS` jobs to raise `COD_REMITTANCE_OVERDUE` operational exceptions after 24 hours.
