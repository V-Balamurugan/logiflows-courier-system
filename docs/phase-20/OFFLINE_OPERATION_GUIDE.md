# LogiFlows Smart Parcel System — Offline Operation & Synchronization Guide

**Backend:** `OfflineSyncService` (`/api/v1/agent-ops/offline-sync*`), `OfflineSyncEvent` (`offline_sync_events`)  
**Frontend:** `frontend/src/utils/offlineQueue.ts`, `frontend/src/hooks/useNetworkResilience.ts`, `frontend/src/contexts/AuthContext.tsx`

---

## 1. Local Offline Queueing & Security Boundaries

- Delivery agents experiencing weak Virudhunagar rural mobile connectivity queue non-sensitive field actions (`GPS_PING`, `PICKUP_ARRIVAL`, `DELIVERY_ARRIVAL`, `HEARTBEAT`) in browser `localStorage` via `offlineQueue.ts`.
- **Secret Stripper:** Sensitive keys (`otp`, `otp_code`, `password`, `token`, `secret`, `qr_payload`, `signature_data`) are automatically stripped before queueing offline.
- **Logout Cache Purge:** Calling `logout()` in `AuthContext.tsx` invokes `clearOfflineCache()`, wiping queued offline payloads, cached parcel views, and tokens from browser storage so shared field devices never leak tenant data across accounts.

## 2. Batch Sync, Idempotency & Conflict Handling

1. When connectivity resumes, queued events batch-submit to `POST /api/v1/agent-ops/offline-sync`.
2. **Idempotency Replay:** Duplicate `(actor_user_id, idempotency_key)` submissions are skipped (`duplicates_ignored` incremented, original sync state preserved).
3. **State Conflicts:** Stale actions referencing already-`DELIVERED` or `CANCELLED` parcels are recorded with `status="CONFLICT"` and reported back (`conflicts` count) for operator inspection (`/agent-ops/offline-sync/history`) instead of corrupting finalized shipment state.
