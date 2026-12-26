# Phase 19 — Firebase Authentication, RTDB & FCM Integration Reference

**Project Configured (`logflows-73798`):**
- Web SDK App (`frontend/.env.development.local`, gitignored) & Service Worker ([firebase-messaging-sw.js](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/frontend/public/firebase-messaging-sw.js))
- Backend Project Binding (`backend/.env`, gitignored; [firebase/.firebaserc](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/firebase/.firebaserc))
- RTDB Endpoint: `https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app`

---

## 1. Integrated Subsystems

1. **Firebase Authentication ([firebase_auth.py](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/backend/app/integrations/firebase_auth.py)):**
   - Supports `AUTH_PROVIDER=jwt | hybrid | firebase`.
   - Validates signature, expiry, issuer, audience/project (`logflows-73798`), and optional verified email & server revocation (`tokens_valid_after`).
   - Enforces `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL=false` by default — unlinked Firebase users must bind through authenticated `POST /api/v1/auth/firebase/link` rather than implicit email matching.
   - Ignores custom role claims in Firebase tokens; RBAC always resolves from PostgreSQL `User`.

2. **Firebase Realtime Database Live GPS ([firebase_realtime.py](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/backend/app/integrations/firebase_realtime.py), [database.rules.json](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/firebase/database.rules.json)):**
   - Tracks `FirebaseTrackingSession` rows in PostgreSQL, writes `/tracking_acl/{session_key}` + `/active_tracking/{org_id}/{session_key}` cleanly (`30s` interval), and revokes ACLs when routes complete or cancel.
   - **Browser Limitation:** Foreground/active-tab browser Geolocation API updates pause when a mobile browser tab is backgrounded or screen-locked; native continuous background tracking requires a mobile wrapper or foreground wake lock.
   - Automated rules verification tests defined in [firebase/tests/rules.test.mjs](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/firebase/tests/rules.test.mjs) covering unauthorized reads, cross-tenant writes, expiry, ended sessions, and coordinate bounds.

3. **Firebase Cloud Messaging ([firebase_messaging.py](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/backend/app/integrations/firebase_messaging.py), [pushNotifications.ts](file:///c:/Users/PUTTU/Desktop/logiflows%20courier%20site/frontend/src/services/pushNotifications.ts)):**
   - Integrates into `WebPushNotificationAdapter` -> `NotificationProvider.FCM` without bypassing `DomainOutboxEvent`.
   - Registers `/firebase-messaging-sw.js` background service worker without embedding secrets or PII in notification payloads, and auto-revokes invalid/unregistered FCM tokens.
