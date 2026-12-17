# LogiFlows Pricing, Payments, GST Tax & Refund Operational Guide

## 1. Tariff Versioning & Quotation Locking
- **Tariff Updates:** Creating or updating a tariff via `POST /api/v1/tariffs` preserves all prior `TariffVersion` rows and increments `version_number`. Historical bookings and active quotations remain bound to the `tariff_version_id` under which they were created.
- **Persistent Quotations:** `POST /api/v1/quotations/calculate` calculates road distance (`OSRMAdapter` or flagged `ESTIMATED_LOCAL_FALLBACK`), volumetric weight (`L x W x H / divisor`), chargeable weight, zone multiplier (local vs interdistrict), discounts, COD fees, and GST split (intra-state `CGST + SGST` vs inter-state `IGST`) server-side in `Decimal`.
- **Quotation Expiry & Tamper Prevention:** Quotations expire after `QUOTATION_VALIDITY_MINUTES` (default `60`). Bookings submitted with an expired, already-accepted, or cross-organization quotation are rejected with HTTP `409` or `400`.

## 2. Payment Provider Adapters & Security Controls
- **Replaceable Architecture (`payment_adapters.py`):**
  - `DEMO` (`DemoPaymentProvider`): Enabled only when `PAYMENT_SANDBOX_ENABLED=true` and `ENVIRONMENT != production`. Validated via `Settings` model validator at startup.
  - `RAZORPAY` (`RazorpayPaymentProvider`): Uses Razorpay Orders API v1 and HMAC-SHA256 verification (`order_id|payment_id`, webhook `X-Razorpay-Signature`). Disabled until `RAZORPAY_ENABLED=true` with explicit API keys.
  - `CASH` / `CORPORATE_CREDIT`: Handled without external card/UPI gateways.
- **PCI & Credential Discipline:** Raw PAN card numbers, CVVs, and UPI PINs are never persisted or accepted in verification payloads.
- **Webhook Idempotency (`POST /api/v1/payment-webhooks/{provider}`):** Rejects unverified HMAC signatures (`401`), enforces unique `(provider, external_event_id)` constraint in `payment_provider_events`, and acquires row-level locks (`SELECT ... FOR UPDATE` on PostgreSQL) so concurrent duplicate webhook deliveries trigger capture, invoicing, and ledger posting at most once.

## 3. GST Invoices & Credit Notes
- `TAX_INVOICE` is issued for GST-taxable shipments (with CGST+SGST or IGST breakdown and HSN/SAC `996812`); tax-exempt/unregistered entities receive `BILL_OF_SUPPLY`.
- PDF download: `GET /api/v1/invoices/{invoice_id}/pdf` renders an A4 ReportLab tax invoice scoped to customer ownership or organization staff.
- Refund execution issues an auditable `CreditNote` (`CN-{period}-{seq}`) whose cumulative credited amount can never exceed the invoice total.

## 4. Maker-Checker Refund Policy
- Refunds exceeding `REFUND_MAKER_CHECKER_THRESHOLD_INR` (`INR 1000.00`) or initiated by customers require independent manager approval (`approved_by_id != requested_by_id`).
- Concurrent excess refunds are blocked against `(captured_amount - refunded_amount)` inside locked payment transactions.
