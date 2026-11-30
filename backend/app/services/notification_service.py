"""Notification service delivering SMS, WhatsApp, and email alerts via console/adapters."""
from datetime import datetime, timezone
import logging
from typing import Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import NotificationChannel, NotificationProvider, NotificationStatus
from app.models.notification import NotificationRecord

logger = logging.getLogger(__name__)


class NotificationService:
    """Service for dispatching delivery and status milestone notifications."""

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
    ) -> NotificationRecord:
        """Log and dispatch customer alert via configured notification provider."""
        record = NotificationRecord(
            organization_id=organization_id,
            recipient_phone=recipient_phone,
            recipient_email=recipient_email,
            channel=channel,
            template_id=template_id,
            message_body=message_body,
            status=NotificationStatus.SENT,
            provider=provider,
            sent_at=datetime.now(timezone.utc),
        )

        try:
            db.add(record)
            db.flush()
            logger.info(
                "[%s %s] To: %s | Message: %s",
                provider.value,
                channel.value,
                recipient_phone or recipient_email,
                message_body,
            )
        except Exception as e:
            logger.error("Failed to persist notification record: %s", e)
            record.status = NotificationStatus.FAILED
            record.error_message = str(e)

        return record

    @staticmethod
    def notify_out_for_delivery(
        db: Session,
        organization_id: int,
        recipient_phone: Optional[str],
        tracking_number: str,
        driver_name: Optional[str],
        eta_minutes: Optional[float],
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
        )

    @staticmethod
    def notify_delivered(
        db: Session,
        organization_id: int,
        recipient_phone: Optional[str],
        tracking_number: str,
        recipient_name: str,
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
        )
