"""Notification service delivering SMS, WhatsApp, email, and persistent user-scoped in-app alerts."""
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import (
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    UserRole,
)
from app.models.notification import NotificationRecord
from app.models.user import User

logger = logging.getLogger(__name__)


class NotificationService:
    """Service for dispatching delivery, custody, escalation, and customer milestone notifications."""

    @staticmethod
    def send(
        db: Session,
        organization_id: int,
        recipient_phone: Optional[str],
        recipient_email: Optional[str],
        message_body: str,
        channel: NotificationChannel = NotificationChannel.SMS,
        template_id: Optional[str] = None,
        provider: NotificationProvider = NotificationProvider.CONSOLE,
        target_user_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        parcel_id: Optional[int] = None,
        category: str = "GENERAL",
        severity: str = "INFO",
        title: Optional[str] = None,
        action_url: Optional[str] = None,
        dedup_key: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> NotificationRecord:
        """Log and dispatch alert via configured notification channel with optional deduplication."""
        if dedup_key:
            existing = (
                db.query(NotificationRecord)
                .filter(NotificationRecord.dedup_key == dedup_key)
                .first()
            )
            if existing:
                return existing

        record = NotificationRecord(
            organization_id=organization_id,
            target_user_id=target_user_id,
            branch_id=branch_id,
            parcel_id=parcel_id,
            recipient_phone=recipient_phone,
            recipient_email=recipient_email,
            channel=channel,
            category=category,
            severity=severity,
            title=title,
            template_id=template_id,
            message_body=message_body,
            action_url=action_url,
            dedup_key=dedup_key,
            is_read=False,
            metadata_json=json.dumps(metadata) if metadata else None,
            status=NotificationStatus.SENT,
            provider=provider,
            sent_at=datetime.now(timezone.utc),
        )

        try:
            with db.begin_nested():
                db.add(record)
                db.flush()
            msg_lower = (message_body or "").lower()
            safe_body = (
                "[REDACTED_OTP_NOTIFICATION]"
                if category in {"DELIVERY_OTP", "PICKUP_OTP"}
                or "otp is " in msg_lower
                or "pickup code " in msg_lower
                else message_body
            )
            logger.info(
                "[%s %s] To: %s | Message: %s",
                provider.value,
                channel.value,
                target_user_id or recipient_phone or recipient_email,
                safe_body,
            )
        except IntegrityError:
            if dedup_key:
                existing = (
                    db.query(NotificationRecord)
                    .filter(NotificationRecord.dedup_key == dedup_key)
                    .first()
                )
                if existing:
                    return existing
            raise
        except Exception as e:
            logger.error("Failed to persist notification record: %s", e)
            record.status = NotificationStatus.FAILED
            record.error_message = str(e)

        return record

    @classmethod
    def send_in_app_to_user(
        cls,
        db: Session,
        user: User,
        *,
        organization_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        parcel_id: Optional[int] = None,
        category: str = "GENERAL",
        severity: str = "INFO",
        title: str,
        message_body: str,
        template_id: Optional[str] = None,
        action_url: Optional[str] = None,
        dedup_key: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> NotificationRecord:
        """Persist an explicit user-targeted in-app notification row."""
        org_id = organization_id or user.organization_id
        if not org_id and parcel_id:
            from app.models.parcel import Parcel

            parcel = db.query(Parcel).filter(Parcel.id == parcel_id).first()
            if parcel:
                org_id = parcel.booking_organization_id or (
                    parcel.origin_branch.organization_id if parcel.origin_branch else None
                )
        if not org_id:
            from app.models.organization import Organization

            first_org = db.query(Organization.id).order_by(Organization.id.asc()).first()
            org_id = int(first_org[0]) if first_org else 1

        return cls.send(
            db=db,
            organization_id=int(org_id),
            recipient_phone=user.phone,
            recipient_email=user.email,
            message_body=message_body,
            channel=NotificationChannel.IN_APP,
            template_id=template_id,
            provider=NotificationProvider.CONSOLE,
            target_user_id=user.id,
            branch_id=branch_id if branch_id is not None else user.branch_id,
            parcel_id=parcel_id,
            category=category,
            severity=severity,
            title=title,
            action_url=action_url,
            dedup_key=dedup_key,
            metadata=metadata,
        )

    @staticmethod
    def list_for_user(
        db: Session,
        current_user: User,
        unread_only: bool = False,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        company_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        page: int = 1,
        page_size: int = 20,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Return server-paginated, tenant-scoped notifications without cross-company or OTP leakage."""
        q = db.query(NotificationRecord)
        if current_user.role == UserRole.CUSTOMER:
            q = q.filter(NotificationRecord.target_user_id == current_user.id)
        elif current_user.role == UserRole.DELIVERY_AGENT:
            q = q.filter(
                NotificationRecord.target_user_id == current_user.id,
                ~NotificationRecord.category.in_(["DELIVERY_OTP", "PICKUP_OTP"]),
            )
        elif current_user.role == UserRole.BRANCH_MANAGER:
            q = q.filter(
                ~NotificationRecord.category.in_(["DELIVERY_OTP", "PICKUP_OTP"]),
                or_(
                    NotificationRecord.target_user_id == current_user.id,
                    (
                        (NotificationRecord.target_user_id.is_(None))
                        & (NotificationRecord.organization_id == current_user.organization_id)
                        & (
                            NotificationRecord.branch_id.is_(None)
                            | (NotificationRecord.branch_id == current_user.branch_id)
                        )
                    ),
                ),
            )
        elif current_user.role == UserRole.ORG_ADMIN:
            q = q.filter(
                ~NotificationRecord.category.in_(["DELIVERY_OTP", "PICKUP_OTP"]),
                or_(
                    NotificationRecord.target_user_id == current_user.id,
                    (
                        (NotificationRecord.target_user_id.is_(None))
                        & (NotificationRecord.organization_id == current_user.organization_id)
                    ),
                ),
            )
        else:
            q = q.filter(
                ~NotificationRecord.category.in_(["DELIVERY_OTP", "PICKUP_OTP"]),
                or_(
                    NotificationRecord.target_user_id == current_user.id,
                    NotificationRecord.target_user_id.is_(None),
                ),
            )
            if company_id is not None:
                q = q.filter(NotificationRecord.organization_id == company_id)

        if branch_id is not None and current_user.role in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            q = q.filter(NotificationRecord.branch_id == branch_id)
        if category:
            q = q.filter(NotificationRecord.category == category.strip().upper())
        if severity:
            q = q.filter(NotificationRecord.severity == severity.strip().upper())
        if status_filter:
            try:
                q = q.filter(NotificationRecord.status == NotificationStatus(status_filter.strip().upper()))
            except ValueError:
                pass
        if date_from:
            q = q.filter(NotificationRecord.created_at >= date_from)
        if date_to:
            q = q.filter(NotificationRecord.created_at <= date_to)
        if search and search.strip():
            sp = f"%{search.strip()}%"
            q = q.filter(
                or_(
                    NotificationRecord.title.ilike(sp),
                    NotificationRecord.message_body.ilike(sp),
                )
            )

        unread_count = q.filter(NotificationRecord.is_read == False).count()  # noqa: E712
        if unread_only:
            q = q.filter(NotificationRecord.is_read == False)  # noqa: E712

        total = q.count()
        eff_size = max(1, min(int(limit or page_size), 100))
        eff_page = max(1, int(page))
        rows: List[NotificationRecord] = (
            q.order_by(NotificationRecord.created_at.desc(), NotificationRecord.id.desc())
            .offset((eff_page - 1) * eff_size)
            .limit(eff_size)
            .all()
        )
        return {
            "unread_count": unread_count,
            "total": total,
            "page": eff_page,
            "page_size": eff_size,
            "count": len(rows),
            "notifications": [
                {
                    "id": n.id,
                    "organization_id": n.organization_id,
                    "branch_id": n.branch_id,
                    "parcel_id": n.parcel_id,
                    "related_assignment_id": getattr(n, "related_assignment_id", None),
                    "target_user_id": n.target_user_id,
                    "channel": n.channel.value if n.channel else "IN_APP",
                    "category": n.category,
                    "severity": n.severity,
                    "language": getattr(n, "language", "en") or "en",
                    "title": n.title,
                    "template_id": n.template_id,
                    "template_version": getattr(n, "template_version", 1) or 1,
                    "message_body": n.message_body,
                    "action_url": n.action_url,
                    "is_read": bool(n.is_read),
                    "read_at": n.read_at.isoformat() if n.read_at else None,
                    "status": n.status.value if n.status else "SENT",
                    "provider": n.provider.value if n.provider else "CONSOLE",
                    "provider_message_id": getattr(n, "provider_message_id", None),
                    "attempt_count": getattr(n, "attempt_count", 0) or 0,
                    "delivered_at": n.delivered_at.isoformat() if getattr(n, "delivered_at", None) else None,
                    "created_at": n.created_at.isoformat() if n.created_at else None,
                }
                for n in rows
            ],
        }

    @staticmethod
    def mark_read(db: Session, current_user: User, notification_id: int) -> Dict[str, Any]:
        rec = db.query(NotificationRecord).filter(NotificationRecord.id == notification_id).first()
        if not rec:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
        if rec.target_user_id is not None and rec.target_user_id != current_user.id:
            if current_user.role != UserRole.SUPER_ADMIN:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot modify another user's notification")
        elif rec.target_user_id is None and current_user.role != UserRole.SUPER_ADMIN:
            if rec.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company notification access denied")

        if not rec.is_read:
            rec.is_read = True
            rec.read_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(rec)
        return {"id": rec.id, "is_read": True, "read_at": rec.read_at.isoformat() if rec.read_at else None}

    @staticmethod
    def mark_all_read(db: Session, current_user: User) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        q = db.query(NotificationRecord).filter(NotificationRecord.is_read == False)  # noqa: E712
        if current_user.role == UserRole.CUSTOMER or current_user.role == UserRole.DELIVERY_AGENT:
            q = q.filter(NotificationRecord.target_user_id == current_user.id)
        elif current_user.role in {UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN}:
            q = q.filter(
                or_(
                    NotificationRecord.target_user_id == current_user.id,
                    (
                        (NotificationRecord.target_user_id.is_(None))
                        & (NotificationRecord.organization_id == current_user.organization_id)
                    ),
                )
            )
        else:
            q = q.filter(
                or_(
                    NotificationRecord.target_user_id == current_user.id,
                    NotificationRecord.target_user_id.is_(None),
                )
            )
        updated = q.update(
            {NotificationRecord.is_read: True, NotificationRecord.read_at: now},
            synchronize_session=False,
        )
        db.commit()
        return {"marked_read": int(updated or 0)}

    @staticmethod
    def notify_out_for_delivery(
        db: Session,
        organization_id: int,
        recipient_phone: Optional[str],
        tracking_number: str,
        driver_name: Optional[str],
        eta_minutes: Optional[float],
        parcel_id: Optional[int] = None,
        target_user_id: Optional[int] = None,
    ) -> NotificationRecord:
        eta_str = f"~{int(round(eta_minutes))} min" if eta_minutes is not None else "shortly"
        body = (
            f"LogiFlows Alert: Your shipment #{tracking_number} is out for delivery "
            f"with {driver_name or 'our delivery agent'}. Estimated arrival in {eta_str}."
        )
        return NotificationService.send(
            db=db,
            organization_id=organization_id,
            recipient_phone=recipient_phone,
            recipient_email=None,
            message_body=body,
            channel=NotificationChannel.SMS,
            template_id="OUT_FOR_DELIVERY",
            target_user_id=target_user_id,
            parcel_id=parcel_id,
            category="CUSTOMER_UPDATE",
            severity="INFO",
            title=f"Out for delivery: {tracking_number}",
            action_url=f"/track/{tracking_number}",
        )

    @staticmethod
    def notify_delivered(
        db: Session,
        organization_id: int,
        recipient_phone: Optional[str],
        tracking_number: str,
        recipient_name: str,
        parcel_id: Optional[int] = None,
        target_user_id: Optional[int] = None,
    ) -> NotificationRecord:
        body = (
            f"LogiFlows Alert: Shipment #{tracking_number} has been successfully delivered "
            f"to {recipient_name}. Thank you for choosing LogiFlows!"
        )
        return NotificationService.send(
            db=db,
            organization_id=organization_id,
            recipient_phone=recipient_phone,
            recipient_email=None,
            message_body=body,
            channel=NotificationChannel.SMS,
            template_id="DELIVERED_POD",
            target_user_id=target_user_id,
            parcel_id=parcel_id,
            category="CUSTOMER_UPDATE",
            severity="INFO",
            title=f"Delivered: {tracking_number}",
            action_url=f"/track/{tracking_number}",
        )
