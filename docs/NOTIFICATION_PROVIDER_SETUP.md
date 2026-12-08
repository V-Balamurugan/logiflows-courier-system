# Notification Provider Setup & Circuit Breakers — LogiFlows Global Limited

## Environment Configuration
All external notification providers default to safe disabled / sandbox modes unless explicitly configured:

| Channel | Provider / Adapter | Required Environment Variables | Status Semantics |
| :--- | :--- | :--- | :--- |
| **In-App & SSE** | `InAppNotificationAdapter` + `/api/v1/notifications/stream` | Built-in PostgreSQL + Redis Pub/Sub | `DELIVERED` immediately on persistent DB insert |
| **Email** | `SMTPEmailAdapter` | `EMAIL_NOTIFICATIONS_ENABLED=true`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` | `SENT` on SMTP `250`, upgraded to `DELIVERED` on provider webhook receipt |
| **SMS / WhatsApp** | `SMSNotificationAdapter` | `SMS_NOTIFICATIONS_ENABLED=true`, `SMS_WEBHOOK_URL` (or `MSG91_AUTH_KEY` / `TWILIO_ACCOUNT_SID`) | `SENT` on gateway `2xx`, `DELIVERED` via `/api/v1/notifications/webhooks/{provider}/receipt` |
| **Web Push** | `WebPushNotificationAdapter` | `WEB_PUSH_WEBHOOK_URL` (with VAPID keys if bridged) | Opt-in via user preference (`web_push_enabled`) |
| **n8n Workflows** | `N8nWebhookAdapter` | `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET` | HMAC-SHA256 signed requests + circuit breaker protection |

## Circuit Breaker & Retry Policy
- Provider health is tracked persistently in `notification_provider_health`.
- After `NOTIFICATION_CIRCUIT_BREAKER_THRESHOLD` consecutive failures (default `3`), the circuit transitions to **`OPEN`** for `NOTIFICATION_CIRCUIT_COOLDOWN_SECONDS` (default `60s`), preventing cascading thread exhaustion before transitioning to `HALF_OPEN`.
- User preferences (language `en`/`ta`, channel toggles, quiet hours) are managed at `GET/PUT /api/v1/notifications/preferences` and `/notifications` UI.
