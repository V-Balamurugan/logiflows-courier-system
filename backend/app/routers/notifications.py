"""User-scoped in-app notifications & escalation alert inbox API."""
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.dependencies.auth_deps import get_current_user
from app.models.user import User
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=Dict[str, Any])
def list_my_notifications(
    unread_only: bool = Query(False),
    category: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve persistent in-app notifications scoped to the current user."""
    return NotificationService.list_for_user(
        db,
        current_user,
        unread_only=unread_only,
        category=category,
        limit=limit,
    )


@router.post("/{notification_id}/read", response_model=Dict[str, Any])
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark one notification read."""
    return NotificationService.mark_read(db, current_user, notification_id)


@router.post("/read-all", response_model=Dict[str, Any])
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark all visible notifications read for the current user."""
    return NotificationService.mark_all_read(db, current_user)
