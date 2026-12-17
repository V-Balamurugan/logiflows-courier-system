from datetime import timezone
from typing import List, Optional
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt

from app.database.session import get_db
from app.core.config import settings
from app.core.security import decode_token
from app.models.user import User
from app.models.branch import Branch
from app.models.parcel import Parcel
from app.models.vehicle import Vehicle
from app.models.revoked_token import RevokedToken
from app.models.enums import UserRole

bearer_scheme = HTTPBearer(
    scheme_name="BearerAuth",
    description="Paste a JWT access token from POST /api/v1/auth/login or a Firebase ID token.",
    auto_error=False,
)
oauth2_scheme = bearer_scheme


def get_current_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> str:
    """Returns raw Bearer JWT/Firebase token from Authorization header, enforcing 401 when missing."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


def _resolve_jwt_user(token: str, db: Session, credentials_exception: HTTPException) -> User:
    try:
        payload = decode_token(token)
        token_type = payload.get("type")
        if token_type != "access":
            raise credentials_exception
        user_id_str: str = payload.get("sub")
        if user_id_str is None:
            raise credentials_exception
        user_id = int(user_id_str)
        jti = payload.get("jti")
        token_iat = payload.get("iat")
    except jwt.PyJWTError:
        raise credentials_exception

    if jti:
        is_revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
        if is_revoked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token has been revoked",
                headers={"WWW-Authenticate": "Bearer"},
            )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception
    if user.tokens_valid_after is not None and token_iat is not None:
        tva = (
            user.tokens_valid_after.replace(tzinfo=timezone.utc)
            if user.tokens_valid_after.tzinfo is None
            else user.tokens_valid_after
        )
        if float(token_iat) < tva.timestamp():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session was revoked by administrator",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return user


def get_current_user(
    token: str = Depends(get_current_token),
    db: Session = Depends(get_db)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials or token expired",
        headers={"WWW-Authenticate": "Bearer"},
    )
    auth_mode = (settings.AUTH_PROVIDER or "jwt").strip().lower()
    use_firebase = False
    if auth_mode == "firebase":
        use_firebase = True
    elif auth_mode == "hybrid":
        try:
            unverified_hdr = jwt.get_unverified_header(token)
        except Exception as exc:
            # Never fall back on corrupt/malformed tokens
            raise credentials_exception from exc
        alg = str(unverified_hdr.get("alg") or "").upper()
        # Any RS* or key-ID token must be validated strictly via Firebase Admin (never legacy HS256 JWT)
        use_firebase = bool(unverified_hdr.get("kid")) or alg != settings.ALGORITHM.upper()

    if use_firebase:
        from app.integrations.firebase_auth import (
            resolve_user_for_firebase_identity,
            verify_firebase_id_token,
        )

        identity = verify_firebase_id_token(token, check_revoked=True)
        user = resolve_user_for_firebase_identity(
            db,
            identity,
            allow_verified_email_link=bool(settings.FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL),
        )
        if identity.email_verified and not user.email_verified:
            user.email_verified = True
            db.commit()
    else:
        user = _resolve_jwt_user(token, db, credentials_exception)

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated"
        )
    if user.organization_id:
        if user.organization and not user.organization.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Organization is suspended or deactivated"
            )
        if (
            user.is_demo
            and user.organization
            and not user.organization.is_demo
            and user.organization.onboarding_status in {"ACTIVE", "VERIFIED"}
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Demonstration accounts are isolated from production organizations"
            )
    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user


async def get_current_user_from_token(raw_token: str, db: Session) -> User:
    """Resolve and validate an active User from a raw token or Authorization Bearer header."""
    clean = (raw_token or "").strip()
    if clean.lower().startswith("bearer "):
        clean = clean.split(" ", 1)[1].strip()
    if not clean:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    user = get_current_user(token=clean, db=db)
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


class RoleChecker:
    def __init__(self, allowed_roles: List[UserRole]):
        self.allowed_roles = allowed_roles

    def __call__(self, user: User = Depends(get_current_active_user)) -> User:
        if user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Operation not permitted for role '{user.role.value}'"
            )
        return user


# Common role dependencies
require_super_admin = RoleChecker([UserRole.SUPER_ADMIN])
require_org_admin = RoleChecker([UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN])
require_branch_manager_or_higher = RoleChecker([
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.BRANCH_MANAGER
])
require_staff = RoleChecker([
    UserRole.SUPER_ADMIN,
    UserRole.ORG_ADMIN,
    UserRole.BRANCH_MANAGER,
    UserRole.DELIVERY_AGENT
])
require_customer = RoleChecker([UserRole.CUSTOMER])


def require_verified_customer_or_staff(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Block unverified Firebase customer accounts from booking, payment, or sensitive parcel operations."""
    if (
        current_user.role == UserRole.CUSTOMER
        and (current_user.auth_provider or "jwt") == "firebase"
        and not (current_user.email_verified or current_user.firebase_email_verified)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification required before booking parcels, initiating payments, or accessing parcel history.",
        )
    return current_user


def require_individual_account(current_user: User = Depends(get_current_active_user)) -> User:
    """Prevent shared branch_email demo logins from executing sensitive org-wide or financial actions."""
    if current_user.is_demo_branch_login:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Shared branch demonstration login is restricted to branch counter actions; sign in with an individual account.",
        )
    return current_user


# --- REUSABLE TENANT & BRANCH ISOLATION HELPERS ---

def get_tenant_organization_id(user: User) -> Optional[int]:
    """Returns the organization ID for tenant-scoped operations, or None for SUPER_ADMIN."""
    if user.role == UserRole.SUPER_ADMIN:
        return None
    return user.organization_id


def resolve_scoped_org_id(
    current_user: User = Depends(get_current_user),
    x_organization_id: Optional[int] = Header(default=None, alias="X-Organization-Id"),
) -> Optional[int]:
    """
    Resolve active operational organization context safely.
    - SUPER_ADMIN may supply X-Organization-Id to inspect/manage an authorized company context.
    - Non-SUPER_ADMIN roles are strictly locked to current_user.organization_id; attempting
      to pass a mismatched X-Organization-Id raises HTTP 403 Forbidden.
    """
    if x_organization_id is not None:
        if current_user.role == UserRole.SUPER_ADMIN:
            return x_organization_id
        if current_user.organization_id != x_organization_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-company operational context override is prohibited",
            )
    if current_user.role == UserRole.SUPER_ADMIN:
        return None
    return current_user.organization_id


def verify_branch_tenant(db: Session, current_user: User, branch_id: int) -> Branch:
    """
    Retrieves branch by ID, verifying tenant isolation.
    Returns 404 if not found or belongs to another organization (preventing existence leak).
    """
    branch = db.query(Branch).filter(Branch.id == branch_id).first()
    if not branch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    
    if current_user.role != UserRole.SUPER_ADMIN:
        if not current_user.organization_id or branch.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
        if current_user.role in [UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT]:
            if current_user.branch_id and current_user.branch_id != branch.id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    return branch


def verify_parcel_tenant(db: Session, current_user: User, tracking_number: str) -> Parcel:
    """
    Retrieves parcel by tracking number, enforcing role and tenant isolation.
    Returns 404 if not found or unauthorized (preventing existence leak).
    """
    parcel = db.query(Parcel).filter(Parcel.tracking_number == tracking_number).first()
    if not parcel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

    if current_user.role == UserRole.SUPER_ADMIN:
        return parcel

    if current_user.role == UserRole.CUSTOMER:
        if parcel.customer_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
        return parcel

    # Staff roles: ORG_ADMIN, BRANCH_MANAGER, DELIVERY_AGENT
    if not current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

    origin_org_id = parcel.origin_branch.organization_id if parcel.origin_branch else None
    dest_org_id = parcel.dest_branch.organization_id if parcel.dest_branch else None

    if origin_org_id != current_user.organization_id and dest_org_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

    if current_user.role == UserRole.BRANCH_MANAGER:
        if current_user.branch_id and current_user.branch_id not in [parcel.origin_branch_id, parcel.dest_branch_id]:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")

    return parcel


def verify_vehicle_tenant(db: Session, current_user: User, vehicle_id: int) -> Vehicle:
    """
    Retrieves vehicle by ID, enforcing tenant isolation.
    Returns 404 if not found or belongs to another organization.
    """
    vehicle = db.query(Vehicle).filter(Vehicle.id == vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    if current_user.role == UserRole.SUPER_ADMIN:
        return vehicle

    if not current_user.organization_id or vehicle.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
        if vehicle.branch_id and vehicle.branch_id != current_user.branch_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vehicle not found")

    return vehicle


def verify_employee_tenant(db: Session, current_user: User, employee_id: int) -> User:
    """
    Retrieves employee by ID, enforcing tenant isolation.
    Returns 404 if not found or belongs to another organization.
    """
    emp = db.query(User).filter(User.id == employee_id, User.role != UserRole.CUSTOMER).first()
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    if current_user.role == UserRole.SUPER_ADMIN:
        return emp

    if not current_user.organization_id or emp.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
        if emp.branch_id and emp.branch_id != current_user.branch_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    return emp
