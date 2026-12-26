# LogiFlows Global Limited — Customer Account Migration Guide

## Purpose

Existing customers who registered under legacy local JWT password accounts (stored in Neon PostgreSQL `users` with `firebase_uid IS NULL` and `auth_provider = 'jwt'`) can transition to Firebase Authentication **without losing their primary `user.id`, parcel history, or payment records**, and **without exposing accounts to unverified email takeover**.

---

## Migration Security Policy

1. **No Blind Auto-Linking by Email:** If a verified Firebase user signs in with Google or registers with an email that matches an existing unlinked PostgreSQL account (`firebase_uid IS NULL`), `FirebaseCustomerAuthService.login_customer` / `register_customer` refuses automatic merge and returns HTTP `409 Conflict` with error detail/code `ACCOUNT_MIGRATION_REQUIRED` (or `EMAIL_ALREADY_REGISTERED` for duplicate registrations).
2. **Proof of Ownership Required:** Account linking via `POST /api/v1/auth/firebase/migrate-existing` requires BOTH:
   - A valid verified Firebase ID token in the `Authorization: Bearer <id_token>` header whose email matches the PostgreSQL account.
   - The customer's existing legacy LogiFlows password verified against `user.hashed_password` via `verify_password(...)`.
3. **Strict Role Boundary:** Non-customer staff roles (`DELIVERY_AGENT`, `BRANCH_MANAGER`, `ORG_ADMIN`, `SUPER_ADMIN`) are **explicitly blocked (`403 Forbidden`)** from customer migration. Staff must continue signing in via corporate `/api/v1/auth/login`.
4. **Zero Data Loss:** Linking updates `users.firebase_uid`, `users.auth_provider = 'firebase'`, `users.firebase_email_verified`, `users.email_verified`, and `users.firebase_linked_at` on the existing row, preserving `users.id` and all foreign keys in `parcels`, `customer_profiles`, `payment_orders`, and `notifications`.

---

## End-to-End Customer Migration Flow

1. A legacy customer opens `/login` (Customer tab) and signs in with Firebase (Google Sign-In or newly created Firebase credentials matching their email).
2. Backend `POST /api/v1/auth/firebase/login` detects an unlinked `CUSTOMER` row for that email and responds with HTTP `409` (`ACCOUNT_MIGRATION_REQUIRED`).
3. `LoginPage.tsx` displays an inline **Legacy Account Migration** form prompting the customer to enter their previous LogiFlows password.
4. Submitting calls `POST /api/v1/auth/firebase/migrate-existing` (`authApi.firebaseMigrateExisting`) with the active Firebase ID token + `legacy_password` (+ optional profile fields).
5. Backend verifies password ownership, links `firebase_uid` atomically to the existing `CUSTOMER` record, ensures `CustomerProfile` exists, and returns the updated `UserResponse`.
6. The customer immediately accesses their dashboard with all previous shipments intact.

---

## Account Deactivation & Revocation Handling

- **Backend Deactivation (`is_active = False`):** Any login, refresh, or protected request for a disabled user returns HTTP `403` and logs an error, regardless of whether Firebase still holds a valid token.
- **Session Revocation (`tokens_valid_after`):** When `user.tokens_valid_after` is set ahead of the Firebase token `auth_time` / `iat`, `get_current_user` and `FirebaseCustomerAuthService.login_customer` reject the token with HTTP `401`.
