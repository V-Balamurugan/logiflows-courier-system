# LogiFlows Phase 21 — Cloud Migration Readiness & Adapter Architecture

## 1. Zero Cloud Lock-In Design
All external integrations are separated behind configuration flags (`backend/app/core/config.py`) and adapter boundaries so Phase 21 runs offline/local-first while staying deployable to cloud infrastructure in a future phase:

| Capability | Local / Offline Mode | Future Cloud Mode | Adapter / Config Entry Point |
|---|---|---|---|
| Database | PostgreSQL 16 `logiflows_local` (or SQLite fallback) | Managed PostgreSQL (Neon / Cloud SQL) | `DATABASE_URL`, `DB_POOL_MODE`, `resolve_sqlalchemy_database_url()` |
| Authentication | Local JWT (`AUTH_PROVIDER=jwt`) or Firebase Auth Emulator (`localhost:9099`) | Firebase Authentication + hybrid RBAC | `AUTH_PROVIDER`, `FIREBASE_AUTH_EMULATOR_HOST` |
| Realtime GPS | Polling / DB + Redis + optional Firebase Emulator (`localhost:9000`) | Firebase RTDB | `FIREBASE_REALTIME_GPS_ENABLED`, `FIREBASE_DATABASE_URL` |
| Notifications / OTP | Local Notification Emulator + restricted `/notifications/dev-otp-inbox` | FCM + SMTP/SMS webhooks | `NOTIFICATION_MOCK_IN_NONPROD`, `FIREBASE_PUSH_ENABLED` |
| File Storage | Local filesystem (`LocalStorageAdapter` -> `./local_storage`) | Firebase Storage / S3 | `STORAGE_PROVIDER`, `LOCAL_STORAGE_DIR`, `storage_service.py` |
| Payments | `DemoPaymentProvider` (`TEST_TRANSACTION`) & `CashPaymentProvider` | Razorpay live (`PAYMENT_SANDBOX_ENABLED=false`) | `PAYMENT_SANDBOX_ENABLED`, `RAZORPAY_ENABLED`, `payment_adapters.py` |
| Routing | Local Haversine/Corridor Graph or self-hosted OSRM (`localhost:5000`) | Managed OSRM / OpenRouteService | `ROUTING_PROVIDER`, `OSRM_BASE_URL`, `RoutingEngine` |
| Map Tiles | Configurable `VITE_MAP_TILE_URL` with offline tile fallback styling | Custom TileServer / Mapbox / OSM | `frontend/src/config/mapTiles.ts` |

## 2. Production Templates (Inactive in Phase 21)
Future cloud deployment templates are stored strictly as inactive examples:
- `backend/.env.production.example`
- `frontend/.env.production.example`
- `backend/.env.render.example`

Do not copy or activate production credentials during local Phase 21 verification.
