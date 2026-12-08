# Notification Architecture — LogiFlows Global Limited

## Role-Based Centralized Orchestration (`backend/app/services/notification_hub.py`)
`NotificationHub` separates transactional **In-App persistence** (inside operational or post-commit worker transactions) from **external channel delivery** (executed strictly outside DB locks by `PlatformWorker` via short adapter sessions).

### Recipient Resolution & Tenant Isolation
- `NotificationHub.resolve_recipients_for_event(...)` resolves `CUSTOMER`, `TARGET_USER`, `ASSIGNED_AGENT`, `BRANCH_MANAGER`, `DEST_BRANCH_MANAGER`, `ORG_ADMIN`, and `SUPER_ADMIN` scoped strictly to the parcel's owning `organization_id` / `branch_id`.
- Multi-role users are deduplicated cleanly (`by_user_id`) and inactive users are skipped.

### Bilingual Templates (`en` & `ta`) & IST Customer Timestamps
- `backend/app/services/notification_templates.py` renders English (`en`) and Tamil (`ta`) templates stored in `notification_templates` (with 16 built-in lifecycle defaults).
- `format_ist_timestamp()` formats customer-facing delivery timestamps in **`Asia/Kolkata` (IST)** while storing UTC timestamps in PostgreSQL.
- Tracking numbers (`LF-...`), branch codes, employee IDs, and vehicle registrations (`TN-...`) remain untranslated across both languages.

### Honest Acceptance vs Delivery Semantics
- External channels (`SMTP`, `SMS`, `WEB_PUSH`, `N8N_WEBHOOK`) transition to **`SENT`** when accepted by the provider gateway, and only upgrade to **`DELIVERED`** when a verified provider webhook receipt arrives (`POST /api/v1/notifications/webhooks/{provider}/receipt`).
- Non-production sandbox runs without configured credentials return mock submission markers (`is_mock_or_unverified=True`), never pretending external SMS/email reached a handset.
- OTP codes and secrets are stripped from provider logs and error records (`redact_sensitive_text()`).
