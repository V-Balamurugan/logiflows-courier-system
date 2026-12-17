# Phase 19 — Authentication Migration Guide (JWT -> Hybrid -> Firebase Auth)

## 1. Staged Provider Strategy (`AUTH_PROVIDER`)

- `AUTH_PROVIDER=jwt`: Legacy HS256 JWT tokens issued and refreshed by `/api/v1/auth/login` and `/api/v1/auth/refresh`.
- `AUTH_PROVIDER=hybrid`: Staging migration mode. Inspects JWT header (`kid` / `alg`) in `backend/app/dependencies/auth_deps.py`:
  - `RS256` Firebase ID tokens verify against `FIREBASE_PROJECT_ID` (`check_revoked=True`). By default (`FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL=false`), unlinked Firebase identities are rejected (`401`) rather than auto-linked solely by email match; users or admins must explicitly bind accounts via authenticated `POST /api/v1/auth/firebase/link` (which refuses hijack attempts with `HTTP 409`).
  - Existing HS256 JWT tokens remain valid for not-yet-migrated operational accounts.
- `AUTH_PROVIDER=firebase`: Strict production profile. Rejects legacy local HS256 tokens, disables `/auth/login` & `/auth/refresh`, and forces frontend `AuthContext.tsx` / `client.ts` to acquire and refresh tokens solely through the Firebase SDK.

## 2. Role & Tenant Authority

- Token verification checks signature, expiration, issuer (`https://securetoken.google.com/{FIREBASE_PROJECT_ID}`), audience, Firebase user disablement, optional `FIREBASE_REQUIRE_EMAIL_VERIFIED`, and PostgreSQL `tokens_valid_after` timestamp (`auth_time < tokens_valid_after` returns `401`).
- **Role escalation defense:** Even if a Firebase token contains custom claims like `"role": "SUPER_ADMIN"`, `resolve_user_for_firebase_identity` ignores claims and reads authoritative `role`, `organization_id`, `branch_id`, and `is_active` from PostgreSQL.

## 3. Existing User Onboarding & Rollback

- Super Administrators can inspect `GET /api/v1/auth/firebase/migration-report` for non-destructive readiness counts without exposing password hashes.
- Users migrate via password-reset onboarding (`sendFirebasePasswordReset`) or verified email binding (`POST /api/v1/auth/firebase/link`).
- Rollback requires only setting `AUTH_PROVIDER=hybrid` or `jwt` in Cloud Run configuration; no destructive schema changes occur.
