# Failure Recovery & Graceful Degradation Runbook — LogiFlows Global Limited

## Component Failure Matrix & Safe Fallbacks

| Dependency Failure | System Behavior & Safeguard | Recovery Action |
| :--- | :--- | :--- |
| **Redis Unavailable** | `CacheService` falls back cleanly to bounded in-process TTL cache; SSE streams fall back cleanly to PostgreSQL `Last-Event-ID` outbox replay & `STATE_RESYNC_REQUIRED` directives; rate limiters fall back safely without crash. | Restore Redis 7 container; API pods automatically resume Pub/Sub & distributed cache without restart. |
| **OSRM Down / Timed Out** | `OSRMAdapter` trips bounded circuit breaker and falls back safely to Tamil Nadu road-factor Haversine distance/duration matrix (`source="haversine_fallback"`). | Monitor `/api/v1/system/health-metrics`; circuit auto-recovers on cooldown. |
| **ML Inference / Registry Tampered** | Model hash check catches tampered artifacts; `MLPrediction` degrades safely to deterministic baseline rules (`is_baseline_fallback=true`). | Re-activate verified registry model via `/ai-intelligence` -> Models tab. |
| **External Notification Provider Down** | `PlatformWorker` uses exponential jitter retries; `notification_provider_health` opens circuit after consecutive failures; in-app notifications & core parcel operations stay 100% online. | Check `/notifications` -> Provider Health tab; fix gateway credentials & retry failed jobs on `/system-health`. |
| **Worker Crash Mid-Job** | `PlatformBackgroundJob` and `DomainOutboxEvent` expire `lease_expires_at` automatically; surviving workers reclaim & finish safely; idempotency keys prevent double-charging/double-notifying. | Start standby worker (`python -m app.cli run-platform-worker`) or inspect `/system-health`. |
| **Dispatch Timeout (`900s` SLA)** | Unaccepted pickup requests escalate cleanly to `ESCALATED_MANUAL`, create `OperationalException`, and alert `BRANCH_MANAGER` / `ORG_ADMIN` / `CUSTOMER` for manual assignment. | Open `/exceptions` or `/assignments` to manually assign driver. |
