from datetime import datetime, timezone
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.schemas.auth import (
    FirebaseCustomerLoginRequest,
    FirebaseCustomerMigrateRequest,
    FirebaseCustomerRegisterRequest,
    FirebaseProfileSyncRequest,
    LoginRequest,
    RegisterCustomerRequest,
    TokenRefreshRequest,
    PasswordChangeRequest,
    LogoutRequest,
    Token
)
from app.schemas.user import UserResponse
from app.models.user import User
from app.services.auth_service import AuthService
from app.services.firebase_customer_auth_service import FirebaseCustomerAuthService
from app.dependencies.auth_deps import get_current_user, get_current_token, require_super_admin

router = APIRouter(prefix="/auth", tags=["Authentication"])


class FirebaseLinkRequest(BaseModel):
    firebase_id_token: str = Field(..., min_length=10)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(req: RegisterCustomerRequest, db: Session = Depends(get_db)):
    """Registers a new Customer account."""
    return AuthService.register_customer(db, req)


@router.post("/login", response_model=Token)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate email/password and issue JWT tokens (requires AUTH_PROVIDER=jwt or hybrid; returns 400 when firebase-only)."""
    if (settings.AUTH_PROVIDER or "jwt").strip().lower() == "firebase":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Local JWT password login is disabled when AUTH_PROVIDER=firebase.",
        )
    return AuthService.login(db, req)


@router.post("/refresh", response_model=Token)
def refresh_token(req: TokenRefreshRequest, db: Session = Depends(get_db)):
    """Exchanges a valid refresh token for a new access token (with refresh token rotation)."""
    if (settings.AUTH_PROVIDER or "jwt").strip().lower() == "firebase":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Custom JWT refresh is disabled when AUTH_PROVIDER=firebase; refresh via Firebase SDK.",
        )
    return AuthService.refresh_access_token(db, req.refresh_token)


@router.post("/logout")
def logout(
    req: Optional[LogoutRequest] = None,
    current_token: str = Depends(get_current_token),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Revokes the current access token, optional refresh token, and linked Firebase sessions."""
    refresh_tok = req.refresh_token if req else None
    try:
        AuthService.logout(db, access_token=current_token, user=current_user, refresh_token=refresh_tok)
    except Exception:
        # Firebase tokens have no local HS256 jti; record server-side session revocation timestamp
        current_user.tokens_valid_after = datetime.now(timezone.utc)
        db.commit()
    from app.integrations.firebase_auth import revoke_firebase_sessions_for_user

    revoke_firebase_sessions_for_user(current_user)
    return {"message": "Logged out successfully; session revoked"}


@router.post("/firebase/link", response_model=Dict[str, Any])
def link_firebase_identity(
    req: FirebaseLinkRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Explicitly link an existing authenticated PostgreSQL user to a verified Firebase UID."""
    from app.integrations.firebase_auth import verify_firebase_id_token

    identity = verify_firebase_id_token(req.firebase_id_token, check_revoked=True)
    existing_owner = db.query(User).filter(User.firebase_uid == identity.uid, User.id != current_user.id).first()
    if existing_owner:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This Firebase identity is already linked to another LogiFlows account.",
        )
    if current_user.firebase_uid and current_user.firebase_uid != identity.uid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your account is already linked to a different Firebase UID.",
        )
    current_user.firebase_uid = identity.uid
    current_user.firebase_email_verified = bool(identity.email_verified)
    current_user.firebase_linked_at = datetime.now(timezone.utc)
    db.commit()
    return {"linked": True, "user_id": current_user.id, "firebase_uid": current_user.firebase_uid}


@router.get("/firebase/migration-report", response_model=Dict[str, Any])
def get_firebase_migration_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_super_admin),
):
    """Non-destructive migration readiness report preserving PostgreSQL IDs, roles, and tenancy."""
    from app.integrations.firebase_auth import build_migration_inventory_report

    return build_migration_inventory_report(db)


@router.post("/firebase/register", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def firebase_register_customer(
    req: FirebaseCustomerRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Idempotent Firebase customer registration syncing verified Firebase UID to PostgreSQL CUSTOMER account."""
    client_ip = request.client.host if request.client else None
    return FirebaseCustomerAuthService.register_customer(db, req, ip_address=client_ip)


@router.post("/firebase/login", response_model=Dict[str, Any])
def firebase_login_customer(
    req: FirebaseCustomerLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate a Firebase customer (email/password or Google Sign-In) via verified Firebase ID token."""
    client_ip = request.client.host if request.client else None
    return FirebaseCustomerAuthService.login_customer(db, req, ip_address=client_ip)


@router.post("/firebase/sync-profile", response_model=Dict[str, Any])
def firebase_sync_customer_profile(
    req: FirebaseProfileSyncRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Idempotently complete or synchronize customer profile attributes after Firebase or Google onboarding."""
    return FirebaseCustomerAuthService.sync_profile(db, current_user, req)


@router.post("/firebase/migrate-existing", response_model=Dict[str, Any])
def firebase_migrate_existing_customer(
    req: FirebaseCustomerMigrateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Safely link an existing legacy JWT customer to Firebase ONLY after verifying legacy password ownership."""
    client_ip = request.client.host if request.client else None
    return FirebaseCustomerAuthService.migrate_existing_customer(db, req, ip_address=client_ip)


@router.get("/me", response_model=UserResponse)
def get_current_profile(current_user: User = Depends(get_current_user)):
    """Returns profile details of the authenticated user."""
    return current_user


@router.put("/change-password")
def change_password(
    req: PasswordChangeRequest,
    current_token: str = Depends(get_current_token),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Changes current user password after verifying current credentials and revokes current token."""
    AuthService.change_password(db, current_user, req, current_token=current_token)
    return {"message": "Password updated successfully"}

