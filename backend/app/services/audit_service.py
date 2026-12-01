"""Centralized transactional audit log helper for security, custody, dispatch, and admin actions."""
import json
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.user import User


def record_audit_log(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[Any] = None,
    actor: Optional[User] = None,
    organization_id: Optional[int] = None,
    details: Optional[Any] = None,
    ip_address: Optional[str] = None,
) -> AuditLog:
    """Append an AuditLog record in the active session transaction (caller commits)."""
    serialized_details: Optional[str] = None
    if isinstance(details, str):
        serialized_details = details
    elif details is not None:
        try:
            serialized_details = json.dumps(details, default=str)
        except Exception:
            serialized_details = str(details)

    org_id = organization_id if organization_id is not None else (actor.organization_id if actor else None)
    entry = AuditLog(
        organization_id=org_id,
        actor_id=actor.id if actor else None,
        actor_role=actor.role.value if (actor and hasattr(actor.role, "value")) else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        details=serialized_details,
        ip_address=ip_address,
    )
    db.add(entry)
    return entry
