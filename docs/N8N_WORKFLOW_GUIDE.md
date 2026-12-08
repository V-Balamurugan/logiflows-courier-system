# n8n Workflow Automation Guide — LogiFlows Global Limited

## Reusable Workflows Included
All blueprints live under `deploy/n8n/` and contain zero hardcoded credentials:
1. [`escalation_and_delay_alerts.json`](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/deploy/n8n/escalation_and_delay_alerts.json): Receives HMAC-signed LogiFlows escalation/delay webhooks, verifies `X-LogiFlows-Signature`, strips sensitive fields, and triggers signed supervisor acknowledgements back to `/api/v1/webhooks/inbound/n8n`.
2. [`daily_ops_digest.json`](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/deploy/n8n/daily_ops_digest.json): Scheduled `08:00 Asia/Kolkata` daily digest fetching live metrics from `GET /api/v1/system/health-metrics`.
3. [`failed_notification_alert.json`](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/deploy/n8n/failed_notification_alert.json): Polls every 10 minutes and alerts only when `outbox_dead_lettered > 0`, `failed_or_dead_lettered > 0`, `workers_alive == 0`, or a provider circuit is `OPEN`.

## Inbound Webhook Security (`POST /api/v1/webhooks/inbound/n8n`)
Every inbound callback from n8n to LogiFlows is protected by `WebhookDispatcher.verify_signed_inbound_webhook(...)`:
- **`X-LogiFlows-Signature`**: HMAC-SHA256 hex digest of raw request bytes signed with `N8N_WEBHOOK_SECRET`.
- **`X-LogiFlows-Timestamp`**: ISO-8601 UTC timestamp rejected if older/newer than `±300 seconds`.
- **`X-LogiFlows-Nonce`**: Single-use replay nonce persisted in `webhook_replay_nonces`; duplicate nonces are rejected with **`409 Conflict`**.
- Inbound workflows may **only** acknowledge alerts, trigger safe exception sweeps, or post operational notifications — they **cannot** force parcel custody delivery states or bypass QR/OTP verification.
