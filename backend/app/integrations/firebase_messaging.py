"""Firebase Cloud Messaging (FCM) Device Token Registry & Push Delivery Adapter (Phase 19.5)."""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import time
from typing import Any, Callable, Dict, List, Optional
import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import SessionLocal
from app.integrations.firebase_admin import get_firebase_app
from app.models.enums import NotificationProvider, NotificationStatus
from app.models.firebase import FCMDeviceToken
from app.models.user import User

logger = logging.getLogger(__name__)

# Test-only injectable FCM batch sender hook: fn(tokens: list[str], title: str, body: str, data: dict) -> dict
_test_fcm_sender: Optional[Callable[[List[str], str, str, Dict[str, str]], Dict[str, Any]]] = None


def set_test_fcm_sender(fn: Optional[Callable[[List[str], str, str, Dict[str, str]], Dict[str, Any]]]) -> None:
    global _test_fcm_sender
    if (settings.ENVIRONMENT or "").strip().lower() != "test":
        raise RuntimeError("FCM test sender hook is strictly restricted to ENVIRONMENT=test.")
    _test_fcm_sender = fn


def register_fcm_device_token(
    db: Session,
    *,
    user: User,
    token: str,
    device_platform: str = "WEB",
    device_label: Optional[str] = None,
) -> FCMDeviceToken:
    """Register or refresh an authenticated user's FCM token cleanly without cross-user hijacking leakage."""
    clean_tok = token.strip()
    now = datetime.now(timezone.utc)
    existing = db.query(FCMDeviceToken).filter(FCMDeviceToken.token == clean_tok).first()
    if existing:
        existing.user_id = user.id
        existing.organization_id = user.organization_id
        existing.device_platform = (device_platform or "WEB").strip().upper()[:24]
        existing.device_label = (device_label or existing.device_label or "")[:120] or None
        existing.is_active = True
        existing.revoked_at = None
        existing.last_seen_at = now
        db.commit()
        db.refresh(existing)
        return existing

    row = FCMDeviceToken(
        user_id=user.id,
        organization_id=user.organization_id,
        token=clean_tok,
        device_platform=(device_platform or "WEB").strip().upper()[:24],
        device_label=device_label[:120] if device_label else None,
        is_active=True,
        last_seen_at=now,
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def revoke_fcm_device_token(db: Session, *, user: User, token: str) -> bool:
    """Deactivate an FCM token belonging to the authenticated user."""
    clean_tok = token.strip()
    row = (
        db.query(FCMDeviceToken)
        .filter(FCMDeviceToken.token == clean_tok, FCMDeviceToken.user_id == user.id)
        .first()
    )
    if not row:
        return False
    row.is_active = False
    row.revoked_at = datetime.now(timezone.utc)
    db.commit()
    return True


def dispatch_fcm_push_for_user(
    *,
    user_id: Optional[int],
    title: str,
    body: str,
    metadata: Dict[str, Any],
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    """
    Dispatch push notification to all active FCM tokens for user_id.
    Provider acceptance records status='SENT' (never 'DELIVERED') and automatically revokes invalid/unregistered tokens.
    """
    t0 = time.perf_counter()
    if not user_id:
        return {
            "status": NotificationStatus.FAILED,
            "provider": NotificationProvider.FCM,
            "latency_ms": 0.0,
            "error_detail": "Missing target user_id for FCM push dispatch",
            "is_mock": False,
        }

    own_db = db is None
    session = db or SessionLocal()
    try:
        tokens = (
            session.query(FCMDeviceToken)
            .filter(FCMDeviceToken.user_id == user_id, FCMDeviceToken.is_active == True)
            .all()
        )
        if not tokens:
            return {
                "status": NotificationStatus.SENT if not settings.is_production else NotificationStatus.FAILED,
                "provider": NotificationProvider.MOCK if not settings.is_production else NotificationProvider.FCM,
                "provider_message_id": f"fcm-no-device-{uuid.uuid4().hex[:10]}",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": "No active FCM device tokens registered for user",
                "is_mock": True,
            }

        token_strs = [t.token for t in tokens]
        safe_data = {
            "event_type": str(metadata.get("event_type") or ""),
            "tracking_number": str(metadata.get("tracking_number") or ""),
            "action_path": str(metadata.get("action_path") or ""),
        }

        if _test_fcm_sender is not None and (settings.ENVIRONMENT or "").strip().lower() == "test":
            res = _test_fcm_sender(token_strs, title, body, safe_data)
            invalid_toks = set(res.get("invalid_tokens") or [])
            if invalid_toks:
                now = datetime.now(timezone.utc)
                for row in tokens:
                    if row.token in invalid_toks:
                        row.is_active = False
                        row.revoked_at = now
                session.commit()
            success_cnt = int(res.get("success_count", len(token_strs) - len(invalid_toks)))
            return {
                "status": NotificationStatus.SENT if success_cnt > 0 else NotificationStatus.RETRY_SCHEDULED,
                "provider": NotificationProvider.FCM,
                "provider_message_id": res.get("message_id") or f"fcm-batch-{uuid.uuid4().hex[:12]}",
                "http_status_code": 200 if success_cnt > 0 else 410,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": res.get("error_detail"),
                "is_mock": False,
            }

        app = get_firebase_app()
        if app is None:
            return {
                "status": NotificationStatus.RETRY_SCHEDULED,
                "provider": NotificationProvider.FCM,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": "Firebase Admin SDK not initialized for FCM push",
                "is_mock": True,
            }

        from firebase_admin import messaging

        try:
            msg = messaging.MulticastMessage(
                tokens=token_strs,
                notification=messaging.Notification(title=title, body=body[:240]),
                data=safe_data,
            )
            batch_resp = messaging.send_each_for_multicast(msg, app=app)
        except Exception as exc:
            logger.warning("Firebase FCM push send deferred: %s", type(exc).__name__)
            return {
                "status": NotificationStatus.RETRY_SCHEDULED,
                "provider": NotificationProvider.FCM,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error_detail": f"FCM transport error: {type(exc).__name__}",
                "is_mock": False,
            }
        now = datetime.now(timezone.utc)
        revoked = 0
        for idx, send_res in enumerate(batch_resp.responses):
            if not send_res.success and send_res.exception is not None:
                code = getattr(send_res.exception, "code", "") or ""
                if "UNREGISTERED" in str(code).upper() or "INVALID" in str(code).upper():
                    tokens[idx].is_active = False
                    tokens[idx].revoked_at = now
                    revoked += 1
        if revoked:
            session.commit()

        # FCM send acceptance confirms provider acceptance ('SENT'), not end-device display ('DELIVERED')
        if batch_resp.success_count > 0:
            first_msg_id = next((r.message_id for r in batch_resp.responses if r.success and r.message_id), None)
            return {
                "status": NotificationStatus.SENT,
                "provider": NotificationProvider.FCM,
                "provider_message_id": first_msg_id or f"fcm-{uuid.uuid4().hex[:12]}",
                "http_status_code": 200,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "is_mock": False,
            }

        return {
            "status": NotificationStatus.RETRY_SCHEDULED,
            "provider": NotificationProvider.FCM,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "error_detail": f"FCM rejected all {len(token_strs)} token(s); {revoked} deactivated",
            "is_mock": False,
        }
    finally:
        if own_db:
            session.close()
