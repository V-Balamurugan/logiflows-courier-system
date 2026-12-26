# LogiFlows Global Limited — Firebase Customer Authentication Architecture

**Branch:** `feature/phase19-firebase-customer-auth`  
**Base Branch:** `phase-19/hybrid-cloud-firebase-integration` (`c486351`)  
**Firebase Project:** `logflows-73798`  
**Deployment Region:** Virudhunagar District Prototype (Tamil Nadu, India)

---

## 1. Overview and Role-Based Authentication Boundary

LogiFlows implements a **hybrid, role-separated authentication model**:

| Role | Authentication Provider | Public Signup Allowed? |
|---|---|---|
| `CUSTOMER` | Firebase Authentication (Email/Password & Google Sign-In) | Yes (role forced to `CUSTOMER` by backend) |
| `DELIVERY_AGENT` | Existing corporate JWT password login (`/api/v1/auth/login`) | No |
| `BRANCH_MANAGER` | Existing corporate JWT password login (`/api/v1/auth/login`) | No |
| `ORG_ADMIN` | Existing corporate JWT password login (`/api/v1/auth/login`) | No |
| `SUPER_ADMIN` | Existing corporate JWT password login (`/api/v1/auth/login`) | No |

### Key Security Invariants

1. **Zero Client-Supplied Privilege Escalation:** Registration and profile sync endpoints always hardcode `role = UserRole.CUSTOMER` on the backend. Frontend requests cannot supply `role`, `organization_id`, `branch_id`, or `tenant_id`.
2. **No Firebase Passwords in PostgreSQL:** Passwords for Firebase-authenticated customers are managed exclusively by Firebase Authentication. Backend registration/auto-provisioning generates a random non-guessable sentinel hash (`!firebase-managed-account:<uuid>`) or unmatchable hash so corporate password login cannot be abused for Firebase accounts.
3. **Zero Firebase Token Persistence in `localStorage`:** The frontend uses Firebase Web SDK `browserLocalPersistence` (managed by the Firebase SDK IndexedDB storage). `frontend/src/api/client.ts` injects fresh ID tokens dynamically via `getFreshFirebaseIdToken()` and never writes Firebase ID or refresh tokens into `localStorage`.
4. **No Legacy JWT Fallback for RS256/Malformed Tokens:** In `backend/app/dependencies/auth_deps.py`, `get_current_user` inspects token headers (`RS*` algorithm or `kid` present) and rejects malformed/Firebase verification errors directly with HTTP `401` instead of falling back to HS256 JWT decoding in `hybrid` mode.
5. **Email Verification Guard:** `require_verified_customer_or_staff` (`backend/app/dependencies/auth_deps.py`) enforces `user.firebase_email_verified` / `user.email_verified` before allowing Firebase-authenticated customers to access parcel booking, parcel listings, customer parcel history, or payment endpoints. Staff roles (`DELIVERY_AGENT`, `BRANCH_MANAGER`, `ORG_ADMIN`, `SUPER_ADMIN`) bypass this customer-specific gate.

---

## 2. Backend Implementation

### Core Files

- **`backend/app/services/firebase_customer_auth_service.py`** (`FirebaseCustomerAuthService`)
  - `register_customer(db, payload, claims)`:
    - Validates `accepted_terms` and Indian/international mobile phone format.
    - Handles idempotent repeat submissions for the same `firebase_uid`.
    - Protects against unverified email takeover (`409 ACCOUNT_MIGRATION_REQUIRED` / `EMAIL_ALREADY_REGISTERED` when an unlinked local account exists with the same email).
    - Creates/updates `User` (`auth_provider="firebase"`, `role=UserRole.CUSTOMER`) and `CustomerProfile`.
  - `login_customer(db, payload, claims)`:
    - Rejects disabled (`is_active=False`) accounts (`403`) and revoked Firebase sessions (`tokens_valid_after`, `401`).
    - Rejects non-customer privileged roles on Firebase customer login (`403`).
    - Auto-provisions `CUSTOMER` + `CustomerProfile` on first verified Google Sign-In (`firebase.sign_in_provider == "google.com"`) or returns `409 ACCOUNT_MIGRATION_REQUIRED` if an unlinked legacy customer account shares the email.
  - `sync_profile(db, user, payload, claims)`:
    - Updates allowed customer profile fields (`full_name`, `phone`, `default_address`, `default_city`, `default_pincode`) and syncs `firebase_email_verified` / `email_verified` from verified Firebase claims.
  - `migrate_existing_customer(db, payload, claims)`:
    - Links an existing legacy `CUSTOMER` row (`firebase_uid IS NULL`) to the verified `firebase_uid` **only after** verifying ownership via the existing legacy password (`verify_password`). Preserves `user.id` and all historical parcels/payments.

- **`backend/app/routers/auth.py`**
  - `POST /api/v1/auth/firebase/register`
  - `POST /api/v1/auth/firebase/login`
  - `POST /api/v1/auth/firebase/sync-profile`
  - `POST /api/v1/auth/firebase/migrate-existing`
  - Preserves existing `POST /api/v1/auth/login`, `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/me`.

- **`backend/app/dependencies/auth_deps.py`**
  - Updated `get_current_user` token routing & `email_verified` synchronization.
  - Added `require_verified_customer_or_staff` dependency, wired into `backend/app/routers/parcels.py`, `backend/app/routers/customers.py`, and `backend/app/routers/finance.py`.

---

## 3. Frontend Implementation

### Core Files

- **`frontend/src/services/firebaseAuth.ts`**
  - Configures Firebase Web Auth with `browserLocalPersistence`.
  - Wraps Email/Password registration (`firebaseRegisterWithEmail` + `sendEmailVerification`), Email/Password sign-in (`firebaseSignInAndGetToken`), Google Sign-In popup with `prompt: "select_account"` and automatic `signInWithRedirect` fallback (`firebaseSignInWithGoogle`, `consumeGoogleRedirectResult`), token refresh (`getFreshFirebaseIdToken`, `reloadAndRefreshFirebaseUserToken`), password reset (`sendFirebasePasswordReset` suppressing `auth/user-not-found` enumeration), `subscribeFirebaseIdTokenChanged`, and user-friendly Firebase error mapping (`formatFirebaseAuthError`).
- **`frontend/src/api/client.ts` & `frontend/src/api/auth.ts`**
  - Automatically attaches Firebase ID token on API requests when `hasActiveFirebaseUser()` is true, falling back to `getFreshFirebaseIdToken(true)` on `401` responses without invoking legacy `/api/v1/auth/refresh`.
  - Calls `firebaseRegister`, `firebaseLogin`, `firebaseSyncProfile`, and `firebaseMigrateExisting`.
- **`frontend/src/contexts/AuthContext.tsx`**
  - Subscribes to Firebase `onIdTokenChanged`, processes pending Google OAuth redirects on load, tracks `requiresEmailVerification` and `requiresProfileCompletion`, and keeps employee JWT storage separate.
- **UI Pages & Routes**
  - `frontend/src/pages/LoginPage.tsx`: Customer tab (Email/Password + Google Sign-In + Forgot Password link + legacy customer migration prompt on `409 ACCOUNT_MIGRATION_REQUIRED`) and Staff/Corporate tab (`DELIVERY_AGENT`, `BRANCH_MANAGER`, `ORG_ADMIN`, `SUPER_ADMIN`).
  - `frontend/src/pages/RegisterPage.tsx`: Customer registration via Firebase + phone validation + Terms consent + automatic verification email.
  - `frontend/src/pages/VerifyEmailPage.tsx`: Email verification resend & live verification reload (`/verify-email`).
  - `frontend/src/pages/ForgotPasswordPage.tsx`: Enumeration-safe Firebase password reset (`/forgot-password`).
  - `frontend/src/pages/CompleteProfilePage.tsx`: Phone/name completion flow for OAuth-provisioned customers (`/complete-profile`).
  - `frontend/src/routes/ProtectedRoute.tsx` & `frontend/src/routes/AppRoutes.tsx`: Blocks unverified Firebase customers (`requiresEmailVerification -> /verify-email`) and incomplete Google profiles (`requiresProfileCompletion -> /complete-profile`) from customer dashboard/booking routes while leaving corporate staff routes intact.
