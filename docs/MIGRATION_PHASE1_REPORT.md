# LogiFlows Hybrid Cloud Migration - Phase 1 Repository Audit

**Audit date:** 2026-12-13  
**Repository:** `V-Balamurugan/logiflows-courier-system`  
**Branch:** `phase-19/intelligent-business-analytics`  
**Scope:** Repository analysis, baseline behavior, security, architecture gaps and non-destructive Phase 1 improvements.

## 1. Executive summary

LogiFlows already contains a substantial courier platform implementation. A complete rebuild is not required. The non-destructive Phase 1 direction is to preserve the existing custom-JWT and PostgreSQL/SQLite-compatible implementation while creating a Firebase migration plan, completing the Virudhunagar prototype, and preserving all existing features until destructive consolidation is explicitly approved.

No feature, database table, important dataset or module was deleted.

## 2. Existing functionality

- React 19, TypeScript and Vite frontend with 38 page modules and role-oriented dashboards.
- FastAPI backend with 30 registered routers covering authentication, organizations, branches, customers, parcels, assignments, vehicles, tracking, custody, linehaul, routing, finance and analytics.
- SQLAlchemy 2.x models with Alembic migrations.
- PostgreSQL 16 CI support and SQLite support for local development and tests.
- Five application roles: Super Administrator, Organization Administrator, Branch Manager, Delivery Agent and Customer.
- Tenant and branch isolation dependencies.
- Parcel booking, lifecycle validation, QR custody, tracking, pickup, linehaul, destination receipt and delivery confirmation.
- Manual-first operations with optional GPFD automatic dispatch.
- Leaflet/OpenStreetMap route maps and alternative route support.
- Transactional domain outbox with retry, lease, dead-letter and retention concepts.
- Redis pub/sub support, notification provider abstractions and webhook delivery.
- Virudhunagar regional hierarchy, district polygon serviceability and regional seeding support.
- Automated backend, frontend, E2E, migration and security verification infrastructure.

## 3. Authentication baseline

The current frontend stores `logiflows_token` and `logiflows_refresh_token` in `localStorage`. Axios attaches the access token as a bearer token and supports refresh-token rotation.

The current backend:

- Signs custom JWT access and refresh tokens with PyJWT.
- Hashes passwords with Bcrypt.
- Maps `sub` to a PostgreSQL `User.id`.
- Checks revoked-token records and `tokens_valid_after`.
- Derives roles and tenant scope from PostgreSQL users.
- Enforces organization and branch isolation through reusable dependencies.

This is compatible with the target PostgreSQL authoritative-user model but is not yet Firebase-compatible. Firebase Authentication, Firebase Admin SDK, Firebase UID mapping and Firebase Realtime Database integration are not currently present.

## 4. Database and service baseline

PostgreSQL is already supported through SQLAlchemy and Alembic. The configuration defaults to SQLite for local development, while CI and deployment examples support PostgreSQL.

Existing domain events are already written transactionally through `DomainOutboxEvent` and `OutboxService`. This is a suitable foundation for a future Firebase synchronization publisher, subject to explicit adapter implementation and tests.

## 5. Phase 1 risks

| Risk | Impact | Required control |
|---|---|---|
| Firebase migration without dual-auth validation | Account lockout or service interruption | Dual-auth compatibility period and rollback mode |
| Privileged roles trusted from the frontend | Unauthorized privilege escalation | PostgreSQL-only role resolution and server-side RBAC |
| Local Bcrypt/JWT secrets in source or environment | Account compromise | Remove or rotate defaults; fail fast in production |
| Hardcoded demo credentials | Production account exposure | Keep demo seeds blocked outside development/test |
| Legacy custom JWT refresh flow | Migration duplication | Replace only after Firebase parity tests pass |
| Realtime GPS/POD write authorization | Location or evidence tampering | Firebase security rules plus PostgreSQL authorization |
| Outbox publication failure | Inconsistent external state | Retry, lease recovery, DLQ, reconciliation and monitoring |
| Consolidating legacy UI/pages | Operator workflow loss | Preserve routes and features until explicit approval |

## 6. Critical gap inventory

| Area | Current state | Target state | Priority |
|---|---|---|---|
| Identity | Custom JWT/Bcrypt | Firebase Authentication ID tokens + PostgreSQL UID mapping | High |
| User role authority | PostgreSQL current user model | Preserve PostgreSQL as role authority | High |
| Realtime tracking | Backend route/provider and optional Redis | Firebase Realtime Database authorized subscriptions | Medium |
| Push notifications | Notification/provider abstractions | Firebase Cloud Messaging | Medium |
| Proof-of-delivery storage | Not a required core path in the audited baseline | Firebase Storage only if approved and budget permits | Low |
| Primary database | SQLite default / PostgreSQL ready | Neon PostgreSQL production source of truth | High |
| External event publication | Transactional outbox exists | Firebase synchronization publisher | Medium |
| Deployment | Docker, Nginx, Cloud Run/Docker and Vercel guidance | Complete verified Vercel/Cloud Run configuration | Medium |
| Tests | Broad backend and frontend suites | Add Firebase adapter, UID mapping and migration tests | High |

## 7. Destructive-change register

The following decisions remain blocked pending explicit owner approval:

- Consolidating or hiding the Tamil Nadu statewide explorer.
- Archiving the Madurai-Chennai case-study service.
- Removing legacy pickup endpoints or merging them with GPFD.
- Merging overlapping route/live-map pages.
- Hiding or merging duplicate finance/network pages.
- Removing or replacing the legacy static pricing fallback.
- Archiving the legacy statewide CSV dataset or cleaning historical tables.

No destructive action is included in Phase 1.

## 8. Phase 1 implementation completed

- Audited the existing frontend, backend, database, authentication, lifecycle, routing, tests and deployment surfaces.
- Verified that the repository already contains regional/hub/branch and parcel lifecycle functionality.
- Verified that an existing transactional outbox can support Firebase synchronization.
- Created this migration report and a Phase 1 implementation progress document.
- Fixed the missing `AlternativeRouteResult` type import that blocked the frontend production build.

## 9. Phase 1 verification

| Check | Result |
|---|---|
| Frontend build baseline | **Failed** before fix: `AlternativeRouteResult` was missing in `ShipmentJourneyCard.tsx`. |
| Frontend build after fix | **Passed:** `2253` modules transformed and the Vite production bundle completed. |
| Backend targeted auth/RBAC/JWT baseline | **Passed:** `15` tests passed in `48.55s` with one Starlette/httpx deprecation warning. |
| Repository state | Existing unrelated dirty changes were preserved. |
| Destructive changes | None performed. |
| External paid services | None enabled. |
| Firebase credentials | None added or requested. |

## 10. Remaining Phase 1 work

1. Use the verified Python environment for the broader backend suite.
2. Run frontend lint and component tests.
3. Add `.env` documentation for Firebase placeholders without adding credentials.
4. Establish a migration test matrix for custom JWT to Firebase ID tokens.
5. Proceed to Phase 2 only after the broader quality gate is reviewed.

## 11. Phase 2 Neon PostgreSQL verification

The supplied Neon PostgreSQL connection was validated successfully:

- Database: `neondb`
- Database role: `neondb_owner`
- TLS mode: `sslmode=require`
- Alembic target/current revision: `6f7a8b9c0d1e` (head)
- Migration result: full migration chain applied successfully.
- Schema drift: `No new upgrade operations detected.`
- Public schema tables: `103`

No application data, demo records or Virudhunagar seed data were inserted. The Neon credential was used only in the local process environment and was not written to repository files.

Security requirement: because the database credential was exposed in chat, rotate it in the Neon console before external deployment or sharing the project.

## 12. Next implementation phase

Phase 3 should integrate Firebase Authentication behind a compatibility boundary. Preserve the existing custom-JWT flow during migration and add PostgreSQL UID mapping, Firebase Admin token verification and rollback tests before replacing it.
