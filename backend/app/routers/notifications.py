"""User-scoped notification center, preferences, SSE stream, provider health & delivery receipt APIs."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, get_db
from app.dependencies.auth_deps import get_current_user, require_org_admin
from app.models.enums import UserRole
from app.models.reliability import NotificationProviderHealth
from app.models.user import User
from app.services.broadcaster import (
    format_sse_frame,
    replay_outbox_events_since,
    route_event_broadcaster,
    verify_and_consume_stream_token,
)
from app.services.notification_hub import NotificationHub
from app.services.notification_service import NotificationService
from app.services.webhook_dispatcher import WebhookDispatcher

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationPreferencesUpdate(BaseModel):
    preferred_language: Optional[str] = Field(None, pattern="^(en|ta)$")
    in_app_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    web_push_enabled: Optional[bool] = None
    n8n_enabled: Optional[bool] = None
    quiet_hours_start: Optional[str] = Field(None, max_length=8)
    quiet_hours_end: Optional[str] = Field(None, max_length=8)


class FCMDeviceRegisterRequest(BaseModel):
    token: str = Field(..., min_length=12, max_length=512)
    device_platform: str = Field("WEB", pattern="^(WEB|ANDROID|IOS)$")
    device_label: Optional[str] = Field(None, max_length=120)


class FCMDeviceRevokeRequest(BaseModel):
    token: str = Field(..., min_length=12, max_length=512)


@router.get("", response_model=Dict[str, Any])
def list_my_notifications(
    unread_only: bool = Query(False),
    category: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    company_id: Optional[int] = Query(None),
    branch_id: Optional[int] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    limit: Optional[int] = Query(None, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve server-paginated notifications scoped strictly to the signed-in user & tenant."""
    return NotificationService.list_for_user(
        db,
        current_user,
        unread_only=unread_only,
        category=category,
        severity=severity,
        status_filter=status_filter,
        search=search,
        company_id=company_id,
        branch_id=branch_id,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
        limit=limit,
    )


@router.get("/stream")
async def stream_my_notifications(
    request: Request,
    token: Optional[str] = Query(None),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
    auth_db: Session = Depends(get_db),
):
    """
    Authenticated cross-instance SSE notification stream with Last-Event-ID replay & zero long-held DB sessions.
    """
    user_id: Optional[int] = None
    try:
        if token and token.startswith("st_"):
            payload = verify_and_consume_stream_token(token)
            if not payload:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired stream token")
            user_id = int(payload["user_id"])
        else:
            raw_jwt = token
            if not raw_jwt:
                auth_header = request.headers.get("Authorization") or ""
                if not auth_header.lower().startswith("bearer "):
                    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
                raw_jwt = auth_header.split(" ", 1)[1].strip()
            user = get_current_user(token=raw_jwt, db=auth_db)
            user_id = user.id

        replay = replay_outbox_events_since(last_event_id, target_user_id=user_id, db=auth_db, limit=50)
    finally:
        auth_db.close()

    queue = route_event_broadcaster.subscribe_user(user_id)

    async def event_generator():
        seen_ids: set[str] = set()
        connect_frame = {
            "type": "NOTIFICATION_STREAM_CONNECTED",
            "user_id": user_id,
            "resync_required": replay["resync_required"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        yield format_sse_frame(connect_frame)
        for evt in replay["events"]:
            eid = str(evt.get("event_id") or "")
            if eid:
                seen_ids.add(eid)
            yield format_sse_frame(evt)

        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    eid = str(evt.get("event_id") or evt.get("sequence_id") or "")
                    if eid and eid in seen_ids:
                        continue
                    if eid:
                        if len(seen_ids) > 500:
                            seen_ids.clear()
                        seen_ids.add(eid)
                    yield format_sse_frame(evt)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            route_event_broadcaster.unsubscribe_user(user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/preferences", response_model=Dict[str, Any])
def get_my_notification_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pref = NotificationHub.get_user_preferences(db, current_user)
    db.commit()
    return {
        "user_id": current_user.id,
        "preferred_language": pref.preferred_language,
        "in_app_enabled": pref.in_app_enabled,
        "email_enabled": pref.email_enabled,
        "sms_enabled": pref.sms_enabled,
        "web_push_enabled": pref.web_push_enabled,
        "n8n_enabled": pref.n8n_enabled,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
    }


@router.put("/preferences", response_model=Dict[str, Any])
def update_my_notification_preferences(
    req: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pref = NotificationHub.get_user_preferences(db, current_user)
    updates = req.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(pref, k, v)
    if "preferred_language" in updates and updates["preferred_language"]:
        current_user.preferred_language = updates["preferred_language"]
    db.commit()
    db.refresh(pref)
    return {
        "user_id": current_user.id,
        "preferred_language": pref.preferred_language,
        "in_app_enabled": pref.in_app_enabled,
        "email_enabled": pref.email_enabled,
        "sms_enabled": pref.sms_enabled,
        "web_push_enabled": pref.web_push_enabled,
        "n8n_enabled": pref.n8n_enabled,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
    }


@router.get("/providers/health", response_model=Dict[str, Any])
def list_provider_health(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    rows = db.query(NotificationProviderHealth).order_by(NotificationProviderHealth.provider_name.asc()).all()
    return {
        "providers": [
            {
                "provider_name": r.provider_name,
                "circuit_state": r.circuit_state,
                "failure_count": r.failure_count,
                "total_sent": r.total_sent,
                "total_delivered": r.total_delivered,
                "total_failed": r.total_failed,
                "last_error": r.last_error,
                "last_success_at": r.last_success_at.isoformat() if r.last_success_at else None,
            }
            for r in rows
        ]
    }


@router.post("/webhooks/{provider}/receipt", response_model=Dict[str, Any])
async def notification_delivery_receipt_webhook(
    provider: str,
    request: Request,
    x_logiflows_signature: Optional[str] = Header(None),
    x_logiflows_timestamp: Optional[str] = Header(None),
    x_logiflows_nonce: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Receive signed delivery receipt callbacks transitioning SENT -> DELIVERED without false confirmation."""
    raw = await request.body()
    WebhookDispatcher.verify_signed_inbound_webhook(
        db,
        source=f"notif_receipt:{provider}",
        raw_body=raw,
        signature_header=x_logiflows_signature,
        timestamp_header=x_logiflows_timestamp,
        nonce_header=x_logiflows_nonce,
    )
    data = await request.json()
    msg_id = str(data.get("provider_message_id") or "").strip()
    if not msg_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="provider_message_id required")
    return NotificationHub.confirm_delivery_receipt(
        db,
        provider=provider,
        provider_message_id=msg_id,
        delivery_state=str(data.get("status") or "DELIVERED"),
        error_detail=data.get("error_detail"),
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


@router.get("/dev-otp-inbox", response_model=Dict[str, Any])
def get_dev_otp_inbox(
    tracking_number: Optional[str] = Query(None),
    parcel_id: Optional[int] = Query(None),
    category: Optional[str] = Query(None, pattern="^(DELIVERY_OTP|PICKUP_OTP)$"),
    limit: int = Query(20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Restricted non-production OTP emulator inbox for automated tests and local developer inspection."""
    import re
    from app.core.config import settings
    from app.models.notification import NotificationRecord
    from app.models.parcel import Parcel

    if settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dev OTP inbox is strictly disabled in production environments.",
        )
    if current_user.role == UserRole.DELIVERY_AGENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Delivery agents are not permitted to access recipient OTP emulator records.",
        )

    q = db.query(NotificationRecord).filter(
        NotificationRecord.category.in_(["DELIVERY_OTP", "PICKUP_OTP"])
    )
    if category:
        q = q.filter(NotificationRecord.category == category)
    if tracking_number:
        parcel = (
            db.query(Parcel)
            .filter(Parcel.tracking_number == tracking_number.strip().upper())
            .first()
        )
        if not parcel:
            return {
                "environment": settings.ENVIRONMENT,
                "local_otp_emulator": True,
                "is_simulated": True,
                "items": [],
            }
        q = q.filter(NotificationRecord.parcel_id == parcel.id)
    elif parcel_id is not None:
        q = q.filter(NotificationRecord.parcel_id == parcel_id)

    if current_user.role == UserRole.CUSTOMER:
        q = q.filter(NotificationRecord.target_user_id == current_user.id)
    elif current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id:
        q = q.filter(NotificationRecord.organization_id == current_user.organization_id)

    rows = q.order_by(NotificationRecord.id.desc()).limit(limit).all()
    items = []
    for row in rows:
        match = re.search(r"\b(\d{6})\b", row.message_body or "")
        phone = row.recipient_phone or ""
        masked_phone = f"{'*' * max(4, len(phone) - 4)}{phone[-4:]}" if len(phone) >= 4 else None
        items.append(
            {
                "id": row.id,
                "parcel_id": row.parcel_id,
                "category": row.category,
                "template_id": row.template_id,
                "recipient_masked": masked_phone or row.recipient_email,
                "otp_code": match.group(1) if match else None,
                "status": row.status.value if hasattr(row.status, "value") else str(row.status),
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
        )

    return {
        "environment": settings.ENVIRONMENT,
        "local_otp_emulator": True,
        "is_simulated": True,
        "items": items,
    }


@router.get("/devices", response_model=Dict[str, Any])
def list_fcm_devices(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List the authenticated user's registered FCM push devices."""
    from app.models.firebase import FCMDeviceToken

    rows = (
        db.query(FCMDeviceToken)
        .filter(FCMDeviceToken.user_id == current_user.id, FCMDeviceToken.is_active == True)
        .order_by(FCMDeviceToken.last_seen_at.desc())
        .all()
    )
    return {
        "devices": [
            {
                "id": r.id,
                "device_platform": r.device_platform,
                "device_label": r.device_label,
                "last_seen_at": r.last_seen_at.isoformat() if r.last_seen_at else None,
            }
            for r in rows
        ]
    }


@router.post("/devices/register", response_model=Dict[str, Any], status_code=status.HTTP_201_CREATED)
def register_fcm_device(
    req: FCMDeviceRegisterRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Register or rotate an authenticated user's Firebase Cloud Messaging push token."""
    from app.integrations.firebase_messaging import register_fcm_device_token

    row = register_fcm_device_token(
        db,
        user=current_user,
        token=req.token,
        device_platform=req.device_platform,
        device_label=req.device_label,
    )
    return {"registered": True, "device_id": row.id, "device_platform": row.device_platform}


@router.post("/devices/revoke", response_model=Dict[str, Any])
def revoke_fcm_device(
    req: FCMDeviceRevokeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Revoke/deactivate a user's own Firebase Cloud Messaging token."""
    from app.integrations.firebase_messaging import revoke_fcm_device_token

    revoked = revoke_fcm_device_token(db, user=current_user, token=req.token)
    return {"revoked": revoked}
