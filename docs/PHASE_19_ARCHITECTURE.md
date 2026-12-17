# Phase 19 — Hybrid Cloud Target Architecture

## 1. System Topology

LogiFlows Global Limited preserves its existing modular monolith and domain engines while migrating external infrastructure cleanly across low-cost managed tiers:

```text
React 19 + TypeScript + Vite (Vercel)
   ├── Firebase JS SDK Auth / RTDB Subscription / FCM SW (Project: logflows-73798)
   └── HTTPS Axios API (VITE_API_BASE_URL)
            │
            ▼
FastAPI Modular Monolith (Google Cloud Run: minScale=0, maxScale=3, ${PORT:-8000})
   ├── AuthDeps (jwt | hybrid | firebase — PostgreSQL RBAC authority)
   ├── RouteService + OSRM / OpenRouteService / Dijkstra / A* / OR-Tools
   ├── AssignmentService (Manual-First + GPFD) & StateMachine & QR Custody
   ├── FinanceEngine (Decimal) + RegionalActivationService (Virudhunagar active)
   ├── Firebase Admin Integrations (Auth verify, RTDB ACL & telemetry sync, FCM adapter)
   └── Protected Worker Tick (POST /api/v1/system/worker/tick <- Cloud Scheduler OIDC / Secret)
            │
            ▼
Neon Serverless PostgreSQL 16/18 (`-pooler.`, TLS `sslmode=require`, `NullPool` / `cloud_run_small`)
```

## 2. Authoritative Data Ownership Matrix

| Domain | Authoritative Store | Synchronization / Mirror Rules |
|---|---|---|
| Users, 5-Role RBAC, Orgs, Branches, Vehicles, Parcels, Custody, Manifests, Invoices, Ledgers, Outbox, Audit | **Neon PostgreSQL** | Single source of financial and operational truth via Alembic (`6a7b8c9d0e1f`) |
| Auth Credentials, Session Revocation, UID Tokens | **Firebase Authentication** | Verified server-side; `FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL=false` default; PostgreSQL dictates roles |
| Ephemeral Active Route GPS Projection (`/active_tracking`, `/tracking_acl`) | **Firebase Realtime Database** | Mirrors active `FirebaseTrackingSession` only (`30s` throttle), auto-revoked on completion/cancel |
| Browser/Device Push Transport | **Firebase Cloud Messaging (FCM)** | Triggered from `DomainOutboxEvent` via `NotificationHub` -> `FCMNotificationAdapter`; `FCMDeviceToken` ownership stored in PostgreSQL (`SENT` vs `DELIVERED` distinction) |
| POD Signatures / Evidence Files (Optional) | **Firebase Storage (`storage.rules`)** | Authenticated org-scoped `<5MB` `image/*` rules; references & SHA-256 metadata remain in PostgreSQL |
