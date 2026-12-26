# Phase 19 — Firebase Cloud Messaging (FCM) Notification Guide

## 1. Outbox-First Delivery Pipeline

`Domain Event` -> `DomainOutboxEvent` (committed atomically with parcel state) -> `PlatformWorker` -> `NotificationHub` -> `WebPushNotificationAdapter` -> `dispatch_fcm_push_for_user` -> `FCMDeviceToken` tokens -> Firebase Cloud Messaging.

## 2. Device Lifecycle & Delivery Semantics

- **Token Registration (`POST /api/v1/notifications/devices/register`):** Binds active Web/Android/iOS tokens to the authenticated `user_id` & `organization_id`, reassigning ownership if another user signs in on the same browser so cross-user leakage never occurs.
- **Revocation (`POST /api/v1/notifications/devices/revoke`):** User-initiated token deactivation; additionally, any `UNREGISTERED` / `INVALID` exception from `firebase_admin.messaging` automatically marks the token `is_active=False` with `revoked_at`.
- **Honest Status Separation:** Acceptance by FCM sets `NotificationStatus.SENT` (`NotificationProvider.FCM`), never `DELIVERED` until confirmed.
- **No Sensitive Leakage:** Push `data` payloads carry only `event_type`, `tracking_number`, and deep link `action_path` (no OTP digits or full customer addresses).
