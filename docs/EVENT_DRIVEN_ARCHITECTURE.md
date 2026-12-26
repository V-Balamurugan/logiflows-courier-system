# Event-Driven Architecture — LogiFlows Global Limited (Phase 17)

## Overview
LogiFlows connects operational parcel, dispatch, linehaul, custody, and AI ETA state transitions cleanly across a modular FastAPI monolith, PostgreSQL 16 transactional storage, Redis Pub/Sub real-time fan-out, and background job workers without breaking physical QR/OTP custody invariants.

## Standardized Event Envelope (`schema_version = "1.0"`)
Defined in `backend/app/services/domain_events.py`:
- `event_id`: Unique UUID identifier (`evt_<hex>`) used for end-to-end SSE & client duplicate suppression.
- `event_type`: Standardized domain event type (`PARCEL_BOOKED`, `BOOKING_APPROVED`, `DISPATCH_SEARCH_STARTED`, `DISPATCH_OFFER_CREATED`, `DISPATCH_OFFER_ACCEPTED`, `DISPATCH_OFFER_DECLINED`, `ASSIGNMENT_CONFIRMED`, `DISPATCH_ESCALATED`, `PICKUP_NAVIGATION_STARTED`, `PICKUP_ARRIVAL_CONFIRMED`, `PICKUP_QR_VERIFIED`, `PARCEL_PICKED_UP`, `TRANSPORT_TO_BRANCH_STARTED`, `ORIGIN_BRANCH_RECEIVED`, `PARCEL_SORTED`, `MANIFEST_CREATED`, `PARCEL_LOADED`, `LINEHAUL_DEPARTED`, `DESTINATION_BRANCH_ARRIVED`, `DESTINATION_BRANCH_RECEIVED`, `LAST_MILE_ASSIGNED`, `OUT_FOR_DELIVERY`, `RECEIVER_QR_VERIFIED`, `DELIVERY_OTP_VERIFIED`, `SIGNATURE_CAPTURED`, `PARCEL_DELIVERED`, `ETA_UPDATED`, `DELAY_RISK_DETECTED`, `DELIVERY_FAILED`, `RETURN_INITIATED`).
- `schema_version`: `"1.0"`
- `timestamp`: Authoritative UTC ISO-8601 server timestamp.
- `correlation_id`: Request / workflow trace identifier.
- `organization_id`, `branch_id`, `aggregate_type`, `aggregate_id`, `actor_user_id`.
- `payload`: Sanitized dictionary (strips OTP digits, passwords, tokens, raw contact phone/email PII via `sanitize_event_payload()`).

## Cross-Instance SSE Fan-Out & Replay
- `MilestoneBroadcaster` and `RouteEventBroadcaster` (`backend/app/services/broadcaster.py`) share events across multiple FastAPI backend containers using **Redis Pub/Sub** (`logiflows:events:tracking:*`, `logiflows:events:routes:*`).
- SSE endpoints close database sessions **immediately** after auth and lookup (`db.close()`) prior to entering `StreamingResponse` generators so long-lived streams never exhaust SQLAlchemy connection pools.
- Every SSE frame includes `id: <outbox_sequence_id>` and clients reconnect with `Last-Event-ID`. If missed events exceed bounded replay limits or were pruned, the stream emits `STATE_RESYNC_REQUIRED` so the frontend fetches authoritative REST snapshots.
