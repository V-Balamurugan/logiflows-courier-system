"""Firebase Customer Authentication, Safe Onboarding, Profile Sync & Ownership-Verified Legacy Migration."""
from __future__ import annotations

from datetime import datetime, timezone
import re
import secrets
from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.integrations.firebase_auth import verify_firebase_id_token
from app.models.enums import UserRole
from app.models.user import CustomerProfile, User
from app.schemas.auth import (
    FirebaseCustomerLoginRequest,
    FirebaseCustomerMigrateRequest,
    FirebaseCustomerRegisterRequest,
    FirebaseProfileSyncRequest,
)
from app.schemas.user import UserResponse
from app.services.audit_service import record_audit_log
from app.services.auth_service import _check_login_throttle, _clear_login_failures, _record_login_failure


_PHONE_DIGITS_RE = re.compile(r"\D+")


def _normalize_phone(phone: Optional[str]) -> Optional[str]:
    if phone is None:
        return None
    cleaned = phone.strip()
    if not cleaned:
        return None
    digits = _PHONE_DIGITS_RE.sub("", cleaned)
    if len(digits) < 10 or len(digits) > 15:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter a valid contact phone number (10 to 15 digits).",
        )
    return cleaned


def _check_firebase_customer_allowed() -> None:
    mode = (settings.AUTH_PROVIDER or "jwt").strip().lower()
    if mode not in {"firebase", "hybrid"} or not settings.FIREBASE_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Firebase customer authentication is not enabled on this server.",
        )


def _check_not_revoked(user: User, auth_time: Optional[int]) -> None:
    if user.tokens_valid_after is not None and auth_time is not None:
        tva = (
            user.tokens_valid_after.replace(tzinfo=timezone.utc)
            if user.tokens_valid_after.tzinfo is None
            else user.tokens_valid_after
        )
        if float(auth_time) < tva.timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session was revoked. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )


def _ensure_customer_profile(
    db: Session,
    user: User,
    *,
    company_name: Optional[str] = None,
    gst_number: Optional[str] = None,
    default_pickup_address: Optional[str] = None,
    default_delivery_address: Optional[str] = None,
) -> CustomerProfile:
    profile = db.query(CustomerProfile).filter(CustomerProfile.user_id == user.id).first()
    if not profile:
        profile = CustomerProfile(
            user_id=user.id,
            company_name=company_name.strip() if company_name and company_name.strip() else None,
            gst_number=gst_number.strip() if gst_number and gst_number.strip() else None,
            default_pickup_address=(
                default_pickup_address.strip() if default_pickup_address and default_pickup_address.strip() else None
            ),
            default_delivery_address=(
                default_delivery_address.strip() if default_delivery_address and default_delivery_address.strip() else None
            ),
        )
        db.add(profile)
        db.flush()
    else:
        if company_name and company_name.strip():
            profile.company_name = company_name.strip()
        if gst_number and gst_number.strip():
            profile.gst_number = gst_number.strip()
        if default_pickup_address and default_pickup_address.strip():
            profile.default_pickup_address = default_pickup_address.strip()
        if default_delivery_address and default_delivery_address.strip():
            profile.default_delivery_address = default_delivery_address.strip()
    return profile


def _serialize_session_response(user: User) -> Dict[str, Any]:
    verified = bool(user.email_verified or user.firebase_email_verified)
    return {
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
        "requires_email_verification": not verified,
        "requires_profile_completion": not bool(user.phone and str(user.phone).strip()),
    }


class FirebaseCustomerAuthService:
    """Strictly handles public/self-service Firebase authentication exclusively for CUSTOMER role."""

    @staticmethod
    def register_customer(
        db: Session,
        req: FirebaseCustomerRegisterRequest,
        *,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        _check_firebase_customer_allowed()
        if not req.accepted_terms:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="You must accept the Terms of Service and Privacy Policy to register.",
            )

        identity = verify_firebase_id_token(req.firebase_id_token, check_revoked=True)
        if not identity.email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Firebase account must have a valid email address.",
            )

        clean_email = identity.email.strip().lower()
        clean_phone = _normalize_phone(req.phone)
        now = datetime.now(timezone.utc)

        # Idempotent retry support by Firebase UID
        user = db.query(User).filter(User.firebase_uid == identity.uid).first()
        if user is not None:
            if user.role != UserRole.CUSTOMER:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Employee and administrator accounts cannot register via customer onboarding.",
                )
            if not user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Customer account has been deactivated.",
                )
            _check_not_revoked(user, identity.auth_time)
            if req.full_name.strip():
                user.full_name = req.full_name.strip()
            if clean_phone:
                user.phone = clean_phone
            if identity.email_verified:
                user.email_verified = True
                user.firebase_email_verified = True
            _ensure_customer_profile(
                db,
                user,
                company_name=req.company_name,
                gst_number=req.gst_number,
                default_pickup_address=req.default_address,
                default_delivery_address=req.default_address,
            )
            db.commit()
            db.refresh(user)
            return _serialize_session_response(user)

        # Check email collision (prevent staff escalation or unverified account takeover)
        existing_by_email = db.query(User).filter(User.email == clean_email).first()
        if existing_by_email is not None:
            if existing_by_email.role != UserRole.CUSTOMER:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This email belongs to a managed staff or administrator account.",
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists. Sign in or verify your previous password to migrate.",
            )

        # Create customer strictly with UserRole.CUSTOMER and random unguessable placeholder hash (never store Firebase password)
        new_user = User(
            email=clean_email,
            hashed_password=get_password_hash(secrets.token_urlsafe(32)),
            full_name=req.full_name.strip(),
            phone=clean_phone,
            role=UserRole.CUSTOMER,
            is_active=True,
            email_verified=bool(identity.email_verified),
            firebase_uid=identity.uid,
            firebase_email_verified=bool(identity.email_verified),
            auth_provider="firebase",
            firebase_linked_at=now,
            last_login_at=now,
        )
        db.add(new_user)
        db.flush()

        _ensure_customer_profile(
            db,
            new_user,
            company_name=req.company_name,
            gst_number=req.gst_number,
            default_pickup_address=req.default_address,
            default_delivery_address=req.default_address,
        )
        record_audit_log(
            db,
            action="CUSTOMER_FIREBASE_REGISTERED",
            resource_type="USER",
            resource_id=str(new_user.id),
            actor=new_user,
            details={"provider": identity.provider_id or "password", "email_verified": bool(identity.email_verified)},
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(new_user)
        return _serialize_session_response(new_user)

    @staticmethod
    def login_customer(
        db: Session,
        req: FirebaseCustomerLoginRequest,
        *,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        _check_firebase_customer_allowed()
        identity = verify_firebase_id_token(req.firebase_id_token, check_revoked=True)
        now = datetime.now(timezone.utc)

        user = db.query(User).filter(User.firebase_uid == identity.uid).first()
        if user is None:
            clean_email = (identity.email or "").strip().lower()
            existing_by_email = db.query(User).filter(User.email == clean_email).first() if clean_email else None

            if existing_by_email is not None:
                if existing_by_email.role != UserRole.CUSTOMER:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Staff and administrator accounts must sign in through employee credentials.",
                    )
                if existing_by_email.firebase_uid and existing_by_email.firebase_uid != identity.uid:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="This email is already associated with another Firebase identity.",
                    )
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="ACCOUNT_MIGRATION_REQUIRED: Existing customer account found. Verify your previous password to migrate safely.",
                )

            # First-time Google Sign-In customer provisioning
            if (identity.provider_id or "").lower() == "google.com" and clean_email:
                fallback_name = (
                    (req.full_name or "").strip()
                    or str(identity.claims.get("name") or "").strip()
                    or clean_email.split("@", 1)[0]
                )
                user = User(
                    email=clean_email,
                    hashed_password=get_password_hash(secrets.token_urlsafe(32)),
                    full_name=fallback_name[:255],
                    phone=None,
                    role=UserRole.CUSTOMER,
                    is_active=True,
                    email_verified=bool(identity.email_verified),
                    firebase_uid=identity.uid,
                    firebase_email_verified=bool(identity.email_verified),
                    auth_provider="firebase",
                    firebase_linked_at=now,
                    last_login_at=now,
                )
                db.add(user)
                db.flush()
                _ensure_customer_profile(db, user)
                record_audit_log(
                    db,
                    action="CUSTOMER_GOOGLE_PROVISIONED",
                    resource_type="USER",
                    resource_id=str(user.id),
                    actor=user,
                    details={"provider": "google.com", "email_verified": bool(identity.email_verified)},
                    ip_address=ip_address,
                )
            else:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="No LogiFlows customer profile found. Please complete customer registration.",
                    headers={"WWW-Authenticate": "Bearer"},
                )

        if user.role != UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This login flow is restricted to customer accounts.",
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your customer account has been deactivated.",
            )
        _check_not_revoked(user, identity.auth_time)

        if identity.email_verified:
            user.email_verified = True
            user.firebase_email_verified = True
        user.last_login_at = now
        db.commit()
        db.refresh(user)
        return _serialize_session_response(user)

    @staticmethod
    def sync_profile(
        db: Session,
        current_user: User,
        req: FirebaseProfileSyncRequest,
    ) -> Dict[str, Any]:
        if not current_user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is deactivated.",
            )
        if current_user.role != UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer profile sync is restricted to customer accounts.",
            )

        if req.full_name and req.full_name.strip():
            current_user.full_name = req.full_name.strip()
        if req.phone is not None:
            current_user.phone = _normalize_phone(req.phone)

        _ensure_customer_profile(
            db,
            current_user,
            company_name=req.company_name,
            gst_number=req.gst_number,
            default_pickup_address=req.default_pickup_address,
            default_delivery_address=req.default_delivery_address,
        )
        db.commit()
        db.refresh(current_user)
        return _serialize_session_response(current_user)

    @staticmethod
    def migrate_existing_customer(
        db: Session,
        req: FirebaseCustomerMigrateRequest,
        *,
        ip_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Link an existing legacy JWT customer to Firebase ONLY after verifying legacy password ownership."""
        _check_firebase_customer_allowed()
        identity = verify_firebase_id_token(req.firebase_id_token, check_revoked=True)
        if not identity.email:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        clean_email = identity.email.strip().lower()
        _check_login_throttle(clean_email)
        user = db.query(User).filter(User.email == clean_email).first()
        if not user or not verify_password(req.legacy_password, user.hashed_password):
            _record_login_failure(clean_email)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        _clear_login_failures(clean_email)

        if user.role != UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Employee and administrator accounts cannot be migrated through customer self-service.",
            )
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your customer account has been deactivated.",
            )
        if user.firebase_uid and user.firebase_uid != identity.uid:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Account is already linked to a different Firebase identity.",
            )

        now = datetime.now(timezone.utc)
        user.firebase_uid = identity.uid
        user.auth_provider = "firebase"
        user.firebase_email_verified = bool(identity.email_verified)
        user.email_verified = bool(user.email_verified or identity.email_verified)
        user.firebase_linked_at = user.firebase_linked_at or now
        user.last_login_at = now
        _ensure_customer_profile(db, user)

        record_audit_log(
            db,
            action="CUSTOMER_FIREBASE_MIGRATED",
            resource_type="USER",
            resource_id=str(user.id),
            actor=user,
            details={"preserved_user_id": user.id, "email_verified": bool(identity.email_verified)},
            ip_address=ip_address,
        )
        db.commit()
        db.refresh(user)
        return _serialize_session_response(user)
