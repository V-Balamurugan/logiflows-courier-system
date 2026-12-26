# Transactional Outbox Guide — LogiFlows Global Limited

## Purpose
Prevent silent data/notification divergence by recording domain events (`domain_outbox_events`) inside the **exact same ACID database transaction** as operational mutations (parcel booking, review approval, custody state machine transitions, offer acceptance).

- If the operational database transaction fails or rolls back, the outbox row is rolled back atomically.
- If the transaction commits, the event survives API restarts or network blips and is published reliably by `PlatformWorker` / `OutboxService`.

## Implementation (`backend/app/services/outbox_service.py`)
1. `OutboxService.enqueue(...)` writes to `domain_outbox_events` with optional `idempotency_key` deduplication and optionally queues durable notification/webhook child rows in `platform_background_jobs`.
2. `OutboxService.claim_and_publish_batch(...)`:
   - Reclaims expired claims (`status = 'CLAIMED'`, `lease_expires_at < now_utc`).
   - Uses `WITH FOR UPDATE SKIP LOCKED` on PostgreSQL 16 so multiple concurrent workers never claim the same row.
   - Publishes over Redis Pub/Sub & local subscriber queues, transitioning to `PUBLISHED` (`published_at`).
   - On failure, schedules exponential jitter backoff (`RETRY_SCHEDULED`), moving permanently failing records after `max_attempts` to `DEAD_LETTERED`.
3. **Replay & Retention Cleanup:**
   - Operators (`ORG_ADMIN` / `SUPER_ADMIN`) can inspect `/api/v1/system/outbox` and call `POST /api/v1/system/outbox/{id}/replay`.
   - `python -m app.cli cleanup-retention` runs a non-destructive dry-run preview by default (pass `--apply` explicitly to delete expired published rows older than `RETENTION_OUTBOX_DAYS`) without ever touching parcel, custody, POD, billing, or audit records.
