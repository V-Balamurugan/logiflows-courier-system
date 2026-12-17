"""Firebase Authentication ID-Token Verification & PostgreSQL Identity Mapping (Phase 19.3)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.firebase_admin import get_firebase_app
from app.models.user import User

logger = logging.getLogger(__name__)


@dataclass
class FirebaseIdentity:
    uid: str
    email: Optional[str]
    email_verified: bool
    issuer: Optional[str]
    audience: Optional[str]
    auth_time: Optional[int]
    provider_id: Optional[str]
    claims: Dict[str, Any]


# Test-only injectable token verification hook (stays None outside unit test monkeypatching)
_test_verifier: Optional[Callable[[str, bool], Dict[str, Any]]] = None


def set_test_token_verifier(fn: Optional[Callable[[str, bool], Dict[str, Any]]]) -> None:
    """Register a mock Firebase ID token verifier inside isolated pytest suites only."""
    global _test_verifier
    if (settings.ENVIRONMENT or "").strip().lower() != "test":
        raise RuntimeError("Test token verifier hook is strictly restricted to ENVIRONMENT=test.")
    _test_verifier = fn


def verify_firebase_id_token(id_token: str, *, check_revoked: bool = True) -> FirebaseIdentity:
    """
    Verify a Firebase ID token server-side using Firebase Admin SDK.
    Validates signature, expiration, issuer, audience/project, and revocation status.
    Never elevates application authorization from Firebase claims.
    """
    if not id_token or not isinstance(id_token, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Firebase ID token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    decoded: Optional[Dict[str, Any]] = None
    if _test_verifier is not None and (settings.ENVIRONMENT or "").strip().lower() == "test":
        decoded = _test_verifier(id_token, check_revoked)
    else:
        app = get_firebase_app()
        if app is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Firebase authentication provider is not initialized on this server",
            )
        from firebase_admin import auth as fb_auth

        try:
            decoded = fb_auth.verify_id_token(id_token, app=app, check_revoked=check_revoked)
        except fb_auth.ExpiredIdTokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase token has expired",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        except fb_auth.RevokedIdTokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase session has been revoked",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc
        except fb_auth.UserDisabledError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Firebase account has been disabled",
            ) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not verify Firebase ID token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc

    uid = str(decoded.get("uid") or decoded.get("sub") or "").strip()
    if not uid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase token missing subject UID",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expected_project = (settings.FIREBASE_PROJECT_ID or "").strip()
    aud = decoded.get("aud")
    iss = decoded.get("iss")
    if expected_project:
        if aud and aud != expected_project:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase token belongs to an unauthorized project",
                headers={"WWW-Authenticate": "Bearer"},
            )
        expected_iss = f"https://securetoken.google.com/{expected_project}"
        if iss and not settings.FIREBASE_AUTH_EMULATOR_HOST and iss != expected_iss:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Firebase token issuer mismatch",
                headers={"WWW-Authenticate": "Bearer"},
            )

    email = decoded.get("email")
    email_verified = bool(decoded.get("email_verified", False))
    if settings.FIREBASE_REQUIRE_EMAIL_VERIFIED and not email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Verified email address is required to access LogiFlows",
        )

    firebase_meta = decoded.get("firebase") or {}
    return FirebaseIdentity(
        uid=uid,
        email=str(email).strip().lower() if email else None,
        email_verified=email_verified,
        issuer=str(iss) if iss else None,
        audience=str(aud) if aud else None,
        auth_time=decoded.get("auth_time"),
        provider_id=firebase_meta.get("sign_in_provider"),
        claims=decoded,
    )


def resolve_user_for_firebase_identity(
    db: Session,
    identity: FirebaseIdentity,
    *,
    allow_verified_email_link: bool = False,
) -> User:
    """
    Map a verified Firebase identity exclusively to an existing PostgreSQL User.
    Roles, organization ownership, branch scope, and active flags come strictly from PostgreSQL.
    Never creates implicit admin accounts or overwrites an existing linked UID.
    """
    user = db.query(User).filter(User.firebase_uid == identity.uid).first()
    if user is None and allow_verified_email_link and identity.email and identity.email_verified:
        candidate = db.query(User).filter(User.email == identity.email).first()
        if candidate is not None:
            if candidate.firebase_uid and candidate.firebase_uid != identity.uid:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Account email is already bound to a different Firebase UID",
                )
            candidate.firebase_uid = identity.uid
            candidate.firebase_email_verified = True
            candidate.firebase_linked_at = datetime.now(timezone.utc)
            if (candidate.auth_provider or "jwt") == "jwt":
                candidate.auth_provider = "firebase"
            db.commit()
            db.refresh(candidate)
            user = candidate

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No LogiFlows account is mapped to this Firebase identity",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Enforce PostgreSQL server-side revocation timestamp against Firebase auth_time
    if user.tokens_valid_after is not None and identity.auth_time is not None:
        tva = (
            user.tokens_valid_after.replace(tzinfo=timezone.utc)
            if user.tokens_valid_after.tzinfo is None
            else user.tokens_valid_after
        )
        if float(identity.auth_time) < tva.timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session was revoked by administrator",
                headers={"WWW-Authenticate": "Bearer"},
            )

    if identity.email_verified and not user.firebase_email_verified:
        user.firebase_email_verified = True
        db.commit()

    return user


def revoke_firebase_sessions_for_user(user: User) -> bool:
    """Revoke Firebase refresh tokens for a user on logout, password reset, or suspension."""
    if not settings.FIREBASE_ENABLED or not user.firebase_uid:
        return False
    app = get_firebase_app()
    if app is None:
        return False
    from firebase_admin import auth as fb_auth

    try:
        fb_auth.revoke_refresh_tokens(user.firebase_uid, app=app)
        return True
    except Exception:
        logger.warning("Failed to revoke Firebase refresh tokens for user_id=%s", user.id)
        return False


def build_migration_inventory_report(db: Session) -> Dict[str, Any]:
    """
    Generate non-destructive PostgreSQL -> Firebase Auth migration readiness report.
    Preserves all user IDs, roles, organization/branch bindings, and never exports plaintext passwords or hashes.
    """
    users = db.query(User).order_by(User.id.asc()).all()
    linked = [u for u in users if u.firebase_uid]
    unlinked = [u for u in users if not u.firebase_uid]

    by_role: Dict[str, Dict[str, int]] = {}
    pending_onboarding: List[Dict[str, Any]] = []
    for u in users:
        r = u.role.value if hasattr(u.role, "value") else str(u.role)
        bucket = by_role.setdefault(r, {"total": 0, "linked": 0, "unlinked": 0})
        bucket["total"] += 1
        if u.firebase_uid:
            bucket["linked"] += 1
        else:
            bucket["unlinked"] += 1
            pending_onboarding.append(
                {
                    "user_id": u.id,
                    "email": u.email,
                    "role": r,
                    "organization_id": u.organization_id,
                    "branch_id": u.branch_id,
                    "is_active": bool(u.is_active),
                    "onboarding_strategy": "EMAIL_VERIFIED_LINK_OR_PASSWORD_RESET",
                }
            )

    return {
        "total_users": len(users),
        "firebase_linked_count": len(linked),
        "pending_migration_count": len(unlinked),
        "by_role": by_role,
        "pending_users_sample": pending_onboarding[:100],
        "rollback_strategy": "Set AUTH_PROVIDER=hybrid or AUTH_PROVIDER=jwt without dropping users.firebase_uid.",
    }
