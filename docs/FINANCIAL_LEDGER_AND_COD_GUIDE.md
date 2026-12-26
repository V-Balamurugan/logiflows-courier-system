# Financial Ledger, COD Reconciliation, Multi-Company Settlements & Security Guide

## 1. Append-Only Double-Entry Ledger
Every financial event posts a balanced `JournalEntry` + `JournalLine` batch where `sum(DEBIT) == sum(CREDIT)`:

| Account Code | Name | Type | Purpose |
| --- | --- | --- | --- |
| `1010` | Cash Clearing & Branch Drawer | ASSET | Cash at pickup/delivery & unremitted COD cash |
| `1020` | Payment Gateway Receivable | ASSET | Digital UPI/Card gateway captures |
| `1030` | Corporate Credit Receivable | ASSET | Approved corporate credit shipments |
| `2100` | GST Tax Payable | LIABILITY | Collected CGST/SGST/IGST output tax |
| `2200` | Customer Refund Payable | LIABILITY | Refund clearing obligation |
| `2300` | Merchant COD Liabilities | LIABILITY | Pass-through merchant COD goods amount |
| `2400` | Partner Settlement Payable | LIABILITY | Periodic partner payout obligations |
| `4010` | Courier Shipping Revenue | REVENUE | Recognized courier freight revenue (net of GST) |
| `4020` | Platform Fee Revenue | REVENUE | LogiFlows platform commission |
| `5010` | Delivery Operating Expenses | EXPENSE | Approved fuel, toll & operational costs |
| `5020` | Discounts & Credit Notes | EXPENSE | Adjustments & credits |

Posted entries cannot be deleted or edited; errors are corrected exclusively via `POST /api/v1/finance/ledger/entries/{id}/reverse`.

## 2. Cash-on-Delivery (COD) & Branch Remittance Controls
- Recording COD (`POST /api/v1/cod/collections`) separates **Merchant COD Goods Value** (credited to `2300 MERCHANT_COD_LIABILITIES`) from **Shipping Fee Revenue** (`4010` + `2100`).
- **Two-Party Handover:** Delivery agents submit `CashRemittance` batches (`POST /api/v1/cod/remittances`); a different manager acknowledges verified cash (`POST /api/v1/cod/remittances/{id}/acknowledge`). Any variance automatically flags `DISCREPANCY` and generates a `ReconciliationRecord`.

## 3. Multi-Company Settlements & Security Isolation
- `POST /api/v1/settlements/prepare` computes company gross shipping revenue, platform commission, gateway fees, refunds deducted, and separate merchant COD pass-through liabilities.
- Maker-checker requires two distinct administrators (`SETTLEMENT_MAKER_CHECKER_REQUIRED=true`) before marking payouts `PAID`.
- Tenant isolation restricts customers to their own parcels/payments/invoices/refunds and restricts company staff/admins strictly to their assigned `organization_id` across every endpoint.
