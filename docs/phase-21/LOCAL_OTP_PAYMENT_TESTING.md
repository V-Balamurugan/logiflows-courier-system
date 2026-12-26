# LogiFlows Phase 21 — Local OTP Emulator & Payment Simulator Testing

## 1. Local OTP Emulator & Security Redaction
- **Configuration (`backend/app/core/config.py`)**:
  - `DELIVERY_OTP_EXPIRY_SECONDS` (default `300`), `DELIVERY_OTP_MAX_ATTEMPTS` (`5`), `DELIVERY_OTP_RESEND_COOLDOWN_SECONDS` (`30`)
  - `PICKUP_OTP_EXPIRY_SECONDS` (default `172800`), `OTP_MAX_ATTEMPTS` (`5`), `OTP_RESEND_COOLDOWN_SECONDS` (`30`)
- **Log Redaction (`NotificationService.send`)**:
  - Both `DELIVERY_OTP` and `PICKUP_OTP` notifications are logged strictly as `[REDACTED_OTP_NOTIFICATION]` so plaintext 6-digit OTPs never leak into standard backend logs.
  - `NotificationService.list_for_user()` hides both `DELIVERY_OTP` and `PICKUP_OTP` notifications from delivery agents, branch managers, org admins, and super admins.
- **Restricted Dev OTP Inbox (`GET /api/v1/notifications/dev-otp-inbox`)**:
  - Strictly returns `HTTP 403` when `ENVIRONMENT=production`.
  - Strictly returns `HTTP 403` for `DELIVERY_AGENT` accounts.
  - Returns simulated OTP records (`local_otp_emulator: true`, `is_simulated: true`, masked recipient, OTP code, status, timestamp) for matching `CUSTOMER` recipients or non-production `BRANCH_MANAGER` / `ORG_ADMIN` / `SUPER_ADMIN` accounts (optional `tracking_number`, `parcel_id`, `category`, `limit`).

## 2. Local Payment & COD Simulator
- **Supported Simulated Flows**:
  - Prepaid simulated gateway (`DemoPaymentProvider` when `PAYMENT_SANDBOX_ENABLED=true` in non-production)
  - `CASH_ON_PICKUP`, `CASH_ON_DELIVERY` / `COD` (`CashPaymentProvider` + `CashAndCODService`)
  - `CORPORATE_CREDIT` (`CorporateCreditProvider`)
  - Signed sandbox webhook simulation (`POST /api/v1/finance/payment-webhooks/DEMO`) with replay deduplication (`PaymentProviderEvent`)
  - Refunds and double-entry ledger reconciliation
- **Explicit Test Labeling**:
  - `DemoPaymentProvider.create_order()` embeds `"label": "TEST_TRANSACTION"`, `"simulated": true`, `"sandbox": true`.
  - `PaymentResponse` exposes computed fields `is_simulated` (`bool`) and `simulation_label` (`"TEST_TRANSACTION"` when demo/sandbox).
  - Production environments strictly reject `DemoPaymentProvider` (`HTTP 403`) unless real credentials (`RAZORPAY_ENABLED=true`) are configured.
