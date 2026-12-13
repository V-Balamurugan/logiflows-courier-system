"""Centralized role-based notification orchestrator separating in-app persistence from durable worker external delivery."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import random
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import SessionLocal
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchPolicy
from app.models.enums import (
    AssignmentStatus,
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    UserRole,
)
from app.models.lifecycle import OperationalException
from app.models.notification import NotificationRecord
from app.models.parcel import Parcel
from app.models.reliability import (
    NotificationDeliveryAttempt,
    NotificationPreference,
    PlatformBackgroundJob,
)
from app.models.user import User
from app.services.broadcaster import route_event_broadcaster
from app.services.notification_providers import (
    ADAPTER_BY_CHANNEL,
    is_circuit_open,
    record_provider_outcome,
    redact_sensitive_text,
)
from app.services.notification_templates import ensure_default_templates, render_notification_template

logger = logging.getLogger(__name__)

# Maps standardized domain events -> target roles, template code, category, severity
EVENT_ROUTING_MATRIX: Dict[str, Dict[str, Any]] = {
    "PARCEL_BOOKED": {
        "template": "PARCEL_BOOKED",
        "category": "BOOKING",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER"},
        "action_path": "/parcels/{parcel_id}",
    },
    "BOOKING_APPROVED": {
        "template": "PENDING_BOOKING_REVIEW",
        "category": "BOOKING",
        "severity": "INFO",
        "roles": {"CUSTOMER"},
        "action_path": "/parcels/{parcel_id}",
    },
    "DISPATCH_OFFER_CREATED": {
        "template": "DISPATCH_OFFER_CREATED",
        "category": "DISPATCH",
        "severity": "INFO",
        "roles": {"TARGET_USER"},
        "action_path": "/driver",
    },
    "ASSIGNMENT_CONFIRMED": {
        "template": "ASSIGNMENT_CONFIRMED",
        "category": "ASSIGNMENT",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ASSIGNED_AGENT"},
        "action_path": "/parcels/{parcel_id}",
    },
    "DISPATCH_ESCALATED": {
        "template": "DISPATCH_ESCALATED",
        "category": "ESCALATION",
        "severity": "CRITICAL",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN", "SUPER_ADMIN"},
        "action_path": "/assignments",
    },
    "PICKUP_NAVIGATION_STARTED": {
        "template": "AGENT_APPROACHING",
        "category": "PICKUP",
        "severity": "INFO",
        "roles": {"CUSTOMER"},
        "action_path": "/track/{tracking_number}",
    },
    "PARCEL_PICKED_UP": {
        "template": "PARCEL_PICKED_UP",
        "category": "CUSTODY",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER"},
        "action_path": "/parcels/{parcel_id}",
    },
    "ORIGIN_BRANCH_RECEIVED": {
        "template": "ORIGIN_BRANCH_RECEIVED",
        "category": "BRANCH",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER"},
        "action_path": "/parcels/{parcel_id}",
    },
    "PARCEL_SORTED": {
        "template": "ORIGIN_BRANCH_RECEIVED",
        "category": "SORTING",
        "severity": "INFO",
        "roles": {"BRANCH_MANAGER"},
        "action_path": "/linehaul",
    },
    "LINEHAUL_DEPARTED": {
        "template": "LINEHAUL_DEPARTED",
        "category": "LINEHAUL",
        "severity": "INFO",
        "roles": {"CUSTOMER", "DEST_BRANCH_MANAGER"},
        "action_path": "/linehaul",
    },
    "DESTINATION_BRANCH_RECEIVED": {
        "template": "DESTINATION_BRANCH_RECEIVED",
        "category": "BRANCH",
        "severity": "INFO",
        "roles": {"CUSTOMER", "DEST_BRANCH_MANAGER"},
        "action_path": "/assignments",
    },
    "LAST_MILE_ASSIGNED": {
        "template": "ASSIGNMENT_CONFIRMED",
        "category": "ASSIGNMENT",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ASSIGNED_AGENT"},
        "action_path": "/driver",
    },
    "OUT_FOR_DELIVERY": {
        "template": "OUT_FOR_DELIVERY",
        "category": "DELIVERY",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ASSIGNED_AGENT"},
        "action_path": "/track/{tracking_number}",
    },
    "PARCEL_DELIVERED": {
        "template": "PARCEL_DELIVERED",
        "category": "DELIVERY",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/parcels/{parcel_id}",
    },
    "ETA_UPDATED": {
        "template": "ETA_UPDATED",
        "category": "ETA_UPDATE",
        "severity": "INFO",
        "roles": {"CUSTOMER"},
        "action_path": "/track/{tracking_number}",
    },
    "DELAY_RISK_DETECTED": {
        "template": "DELAY_RISK_DETECTED",
        "category": "DELAY_RISK",
        "severity": "WARNING",
        "roles": {"BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/ai-intelligence",
    },
    "DELIVERY_FAILED": {
        "template": "DELIVERY_FAILED",
        "category": "EXCEPTION",
        "severity": "CRITICAL",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/exceptions",
    },
    "RETURN_INITIATED": {
        "template": "DELIVERY_FAILED",
        "category": "EXCEPTION",
        "severity": "WARNING",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/exceptions",
    },
    "PAYMENT_CAPTURED": {
        "template": "PAYMENT_CAPTURED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "PAYMENT_FAILED": {
        "template": "PAYMENT_FAILED",
        "category": "FINANCE",
        "severity": "WARNING",
        "roles": {"CUSTOMER"},
        "action_path": "/parcels/{parcel_id}",
    },
    "INVOICE_GENERATED": {
        "template": "INVOICE_GENERATED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "CASH_COLLECTED": {
        "template": "COD_COLLECTED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "COD_COLLECTED": {
        "template": "COD_COLLECTED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "COD_REMITTED": {
        "template": "COD_REMITTED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"TARGET_USER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "REFUND_REQUESTED": {
        "template": "REFUND_REQUESTED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"CUSTOMER", "BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "REFUND_COMPLETED": {
        "template": "REFUND_COMPLETED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"CUSTOMER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "COMPANY_SETTLEMENT_CREATED": {
        "template": "COMPANY_SETTLEMENT_CREATED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "COMPANY_SETTLEMENT_SETTLED": {
        "template": "COMPANY_SETTLEMENT_SETTLED",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "RECONCILIATION_DISCREPANCY": {
        "template": "RECONCILIATION_DISCREPANCY",
        "category": "FINANCE",
        "severity": "CRITICAL",
        "roles": {"BRANCH_MANAGER", "ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
    "EXPENSE_RECORDED": {
        "template": "PENDING_BOOKING_REVIEW",
        "category": "FINANCE",
        "severity": "INFO",
        "roles": {"ORG_ADMIN"},
        "action_path": "/billing-intelligence",
    },
}


class NotificationHub:
    """Role-aware multi-channel notification coordinator using durable async workers for external dispatch."""

    @staticmethod
    def get_user_preferences(db: Session, user: User) -> NotificationPreference:
        pref = db.query(NotificationPreference).filter(NotificationPreference.user_id == user.id).first()
        if not pref:
            pref = NotificationPreference(
                user_id=user.id,
                preferred_language=getattr(user, "preferred_language", "en") or "en",
                in_app_enabled=True,
                email_enabled=True,
                sms_enabled=True,
                web_push_enabled=False,
                n8n_enabled=False,
            )
            try:
                with db.begin_nested():
                    db.add(pref)
                    db.flush()
            except IntegrityError:
                pref = db.query(NotificationPreference).filter(NotificationPreference.user_id == user.id).first()
        return pref

    @classmethod
    def resolve_recipients_for_event(
        cls,
        db: Session,
        *,
        event_type: str,
        parcel: Optional[Parcel] = None,
        organization_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        target_user_id: Optional[int] = None,
    ) -> List[User]:
        """
        Resolve authorized recipients using role/membership models.
        Strictly prevents cross-company leaks and deduplicates users with multiple roles.
        """
        spec = EVENT_ROUTING_MATRIX.get(event_type, {"roles": {"BRANCH_MANAGER"}})
        roles: Set[str] = set(spec.get("roles", set()))
        org_scope = organization_id or (
            parcel.current_owner_organization_id or parcel.booking_organization_id if parcel else None
        )
        orig_branch = branch_id or (parcel.origin_branch_id if parcel else None)
        dest_branch = parcel.dest_branch_id if parcel else branch_id

        # Respect policy-configured escalation roles if PARCEL dispatch escalated
        if event_type == "DISPATCH_ESCALATED" and org_scope:
            pol = db.query(DispatchPolicy).filter(DispatchPolicy.organization_id == org_scope).first()
            if pol and pol.escalation_notify_roles_json:
                try:
                    configured = json.loads(pol.escalation_notify_roles_json)
                    if isinstance(configured, list):
                        roles = set(roles) | {str(r).upper() for r in configured}
                except Exception:
                    pass

        by_user_id: Dict[int, User] = {}

        if target_user_id and "TARGET_USER" in roles:
            u = db.query(User).filter(User.id == target_user_id, User.is_active == True).first()  # noqa: E712
            if u:
                by_user_id[u.id] = u

        if parcel and parcel.customer_id and "CUSTOMER" in roles:
            u = db.query(User).filter(User.id == parcel.customer_id, User.is_active == True).first()  # noqa: E712
            if u:
                by_user_id[u.id] = u

        if parcel and "ASSIGNED_AGENT" in roles:
            assigns = (
                db.query(DeliveryAssignment)
                .filter(
                    DeliveryAssignment.parcel_id == parcel.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .all()
            )
            for a in assigns:
                if a.employee_id:
                    u = db.query(User).filter(User.id == a.employee_id, User.is_active == True).first()  # noqa: E712
                    if u:
                        by_user_id[u.id] = u

        if org_scope and "BRANCH_MANAGER" in roles:
            bq = db.query(User).filter(
                User.organization_id == org_scope,
                User.role == UserRole.BRANCH_MANAGER,
                User.is_active == True,  # noqa: E712
            )
            if orig_branch:
                bq = bq.filter((User.branch_id == orig_branch) | (User.branch_id.is_(None)))
            for u in bq.limit(20).all():
                by_user_id[u.id] = u

        if org_scope and "DEST_BRANCH_MANAGER" in roles and dest_branch:
            dq = db.query(User).filter(
                User.organization_id == org_scope,
                User.role == UserRole.BRANCH_MANAGER,
                User.branch_id == dest_branch,
                User.is_active == True,  # noqa: E712
            )
            for u in dq.limit(20).all():
                by_user_id[u.id] = u

        if org_scope and "ORG_ADMIN" in roles:
            oq = db.query(User).filter(
                User.organization_id == org_scope,
                User.role == UserRole.ORG_ADMIN,
                User.is_active == True,  # noqa: E712
            )
            for u in oq.limit(10).all():
                by_user_id[u.id] = u

        if "SUPER_ADMIN" in roles:
            sq = db.query(User).filter(User.role == UserRole.SUPER_ADMIN, User.is_active == True).limit(5)  # noqa: E712
            for u in sq.all():
                by_user_id[u.id] = u

        return list(by_user_id.values())

    @classmethod
    def enqueue_event_notifications(cls, db: Session, envelope: Dict[str, Any]) -> List[NotificationRecord]:
        """Create role-scoped IN_APP + queued external-channel NotificationRecords for a committed domain event."""
        event_type = str(envelope.get("event_type", "")).upper()
        spec = EVENT_ROUTING_MATRIX.get(event_type)
        if not spec:
            return []

        ensure_default_templates(db)
        agg_type = str(envelope.get("aggregate_type", "")).upper()
        agg_id = envelope.get("aggregate_id")
        payload = envelope.get("payload") or {}
        parcel: Optional[Parcel] = None
        if agg_type == "PARCEL" and str(agg_id).isdigit():
            parcel = db.query(Parcel).filter(Parcel.id == int(agg_id)).first()
        elif payload.get("tracking_number"):
            parcel = (
                db.query(Parcel)
                .filter(Parcel.tracking_number == str(payload["tracking_number"]).strip().upper())
                .first()
            )

        org_id = envelope.get("organization_id") or (
            parcel.current_owner_organization_id or parcel.booking_organization_id if parcel else 1
        )
        branch_id = envelope.get("branch_id") or (parcel.origin_branch_id if parcel else None)
        recipients = cls.resolve_recipients_for_event(
            db,
            event_type=event_type,
            parcel=parcel,
            organization_id=org_id,
            branch_id=branch_id,
            target_user_id=envelope.get("target_user_id"),
        )
        if not recipients:
            return []

        tpl_params = {
            "tracking_number": payload.get("tracking_number") or (parcel.tracking_number if parcel else "-"),
            "sender_city": payload.get("sender_city") or (parcel.sender_city if parcel else "-"),
            "receiver_city": payload.get("receiver_city") or (parcel.receiver_city if parcel else "-"),
            "location": payload.get("location") or (parcel.current_location if parcel else "-"),
            "agent_label": payload.get("agent_label") or payload.get("employee_code") or "Agent",
            "vehicle_number": payload.get("vehicle_number") or "-",
            "risk_level": payload.get("risk_level") or "HIGH",
            "reason": payload.get("remarks") or payload.get("reason") or "Operational update",
            "exception_type": payload.get("exception_type") or event_type,
            "eta_at": payload.get("eta_at") or (parcel.expected_delivery_date.isoformat() if parcel and parcel.expected_delivery_date else None),
            "event_at": envelope.get("timestamp"),
        }

        created_rows: List[NotificationRecord] = []
        event_id = str(envelope.get("event_id") or uuid.uuid4().hex)
        action_tpl = spec.get("action_path", "/notifications")
        action_url = action_tpl.format(
            parcel_id=parcel.id if parcel else 0,
            tracking_number=tpl_params["tracking_number"],
        )

        now = datetime.now(timezone.utc)
        for user in recipients:
            pref = cls.get_user_preferences(db, user)
            lang = pref.preferred_language or getattr(user, "preferred_language", "en") or "en"
            title, body, tpl_ver = render_notification_template(db, spec["template"], lang, tpl_params)

            # Determine active channels respecting user preferences & platform flags
            channels: List[NotificationChannel] = []
            if pref.in_app_enabled:
                channels.append(NotificationChannel.IN_APP)
            if pref.email_enabled and settings.EMAIL_NOTIFICATIONS_ENABLED and user.email:
                channels.append(NotificationChannel.EMAIL)
            if pref.sms_enabled and settings.SMS_NOTIFICATIONS_ENABLED and user.phone:
                channels.append(NotificationChannel.SMS)
            if pref.n8n_enabled and settings.N8N_ENABLED and settings.N8N_WEBHOOK_URL:
                channels.append(NotificationChannel.N8N_WEBHOOK)

            for ch in channels:
                dkey = f"evt:{event_id}:u:{user.id}:ch:{ch.value}"
                existing = db.query(NotificationRecord).filter(NotificationRecord.dedup_key == dkey).first()
                if existing:
                    created_rows.append(existing)
                    continue

                is_in_app = ch == NotificationChannel.IN_APP
                rec = NotificationRecord(
                    organization_id=int(org_id or 1),
                    target_user_id=user.id,
                    branch_id=branch_id,
                    parcel_id=parcel.id if parcel else None,
                    recipient_phone=user.phone,
                    recipient_email=user.email,
                    channel=ch,
                    category=spec["category"],
                    severity=spec["severity"],
                    language=lang,
                    title=title,
                    template_id=spec["template"],
                    template_version=tpl_ver,
                    template_params_json=json.dumps(tpl_params),
                    message_body=body,
                    action_url=action_url,
                    dedup_key=dkey,
                    is_read=False,
                    status=NotificationStatus.DELIVERED if is_in_app else NotificationStatus.QUEUED,
                    provider=NotificationProvider.CONSOLE,
                    attempt_count=1 if is_in_app else 0,
                    max_attempts=4,
                    sent_at=now if is_in_app else None,
                    delivered_at=now if is_in_app else None,
                    next_retry_at=None if is_in_app else now,
                )
                try:
                    with db.begin_nested():
                        db.add(rec)
                        db.flush()
                    created_rows.append(rec)
                except IntegrityError:
                    continue

                if is_in_app:
                    db.add(
                        NotificationDeliveryAttempt(
                            notification_id=rec.id,
                            attempt_number=1,
                            channel=ch.value,
                            provider=NotificationProvider.CONSOLE.value,
                            status=NotificationStatus.DELIVERED.value,
                            latency_ms=0.1,
                            confirmed_delivered_at=now,
                            attempted_at=now,
                        )
                    )
                else:
                    db.add(
                        PlatformBackgroundJob(
                            job_type="NOTIFICATION_DELIVERY",
                            priority=1 if spec["severity"] == "CRITICAL" else 3,
                            organization_id=int(org_id or 1),
                            branch_id=branch_id,
                            parcel_id=parcel.id if parcel else None,
                            payload_json=json.dumps({"notification_id": rec.id}),
                            status="QUEUED",
                            scheduled_at=now,
                            idempotency_key=f"ndel:{rec.id}",
                        )
                    )

        db.commit()

        # Fan-out real-time in-app toast + unread badge updates post-commit
        for rec in created_rows:
            if rec.target_user_id and rec.channel == NotificationChannel.IN_APP:
                route_event_broadcaster.broadcast_user(
                    rec.target_user_id,
                    "NOTIFICATION_CREATED",
                    {
                        "id": rec.id,
                        "category": rec.category,
                        "severity": rec.severity,
                        "language": rec.language,
                        "title": rec.title,
                        "message_body": rec.message_body,
                        "action_url": rec.action_url,
                        "parcel_id": rec.parcel_id,
                        "created_at": rec.created_at.isoformat() if rec.created_at else None,
                    },
                    sequence_id=rec.id,
                )
        return created_rows

    @classmethod
    def deliver_notification_by_id(cls, notification_id: int, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
        """
        Deliver an external notification cleanly WITHOUT holding a DB transaction open during network calls.
        Separates provider acceptance (`SENT`) from confirmed receipt (`DELIVERED`), with circuit breaker & DLQ.
        """
        now = now_utc or datetime.now(timezone.utc)
        db = SessionLocal()
        try:
            rec = db.query(NotificationRecord).filter(NotificationRecord.id == notification_id).first()
            if not rec:
                return {"status": "NOT_FOUND"}
            if rec.status in {NotificationStatus.DELIVERED, NotificationStatus.DEAD_LETTERED, NotificationStatus.CANCELLED}:
                return {"status": rec.status.value}

            channel = rec.channel or NotificationChannel.IN_APP
            adapter = ADAPTER_BY_CHANNEL.get(channel, ADAPTER_BY_CHANNEL[NotificationChannel.IN_APP])
            prov_name = adapter.provider_enum.value
            if is_circuit_open(db, prov_name, now_utc=now):
                rec.status = NotificationStatus.RETRY_SCHEDULED
                rec.next_retry_at = now + timedelta(seconds=int(settings.NOTIFICATION_CIRCUIT_COOLDOWN_SECONDS or 60))
                rec.error_message = f"Provider circuit {prov_name} OPEN; retry scheduled"
                db.commit()
                return {"status": "RETRY_SCHEDULED", "reason": "circuit_open"}

            rec.status = NotificationStatus.PROCESSING
            rec.attempt_count = int(rec.attempt_count or 0) + 1
            rec.last_attempt_at = now
            attempt_no = rec.attempt_count
            recipient = (
                rec.recipient_email
                if channel == NotificationChannel.EMAIL
                else (rec.recipient_phone or str(rec.target_user_id or ""))
            )
            title = rec.title or "LogiFlows Notification"
            body = rec.message_body
            meta = {
                "notification_id": rec.id,
                "category": rec.category,
                "parcel_id": rec.parcel_id,
                "target_user_id": rec.target_user_id,
                "event_type": rec.category,
                "action_path": rec.action_url,
            }
            db.commit()
        finally:
            db.close()

        # Execute external HTTP/SMTP call with NO active DB transaction!
        try:
            result = adapter.send(recipient=recipient or "", title=title, body=body, metadata=meta)
        except Exception as exc:
            from app.services.notification_providers import ProviderSendResult

            result = ProviderSendResult(
                status=NotificationStatus.RETRY_SCHEDULED,
                provider=adapter.provider_enum,
                error_detail=redact_sensitive_text(str(exc)),
                latency_ms=0.0,
            )

        # Persist attempt & transition state atomically
        db2 = SessionLocal()
        try:
            rec2 = db2.query(NotificationRecord).filter(NotificationRecord.id == notification_id).first()
            if not rec2:
                return {"status": "NOT_FOUND"}
            success = result.status in {NotificationStatus.SENT, NotificationStatus.DELIVERED}
            record_provider_outcome(
                db2,
                provider_name=result.provider.value,
                success=success,
                delivered=(result.status == NotificationStatus.DELIVERED),
                error_detail=result.error_detail,
                now_utc=now,
            )
            safe_err = redact_sensitive_text(result.error_detail)
            attempt = NotificationDeliveryAttempt(
                notification_id=rec2.id,
                attempt_number=attempt_no,
                channel=rec2.channel.value if rec2.channel else "IN_APP",
                provider=result.provider.value,
                status=result.status.value,
                provider_message_id=result.provider_message_id,
                latency_ms=result.latency_ms,
                http_status_code=result.http_status_code,
                error_detail=safe_err,
                confirmed_delivered_at=now if result.status == NotificationStatus.DELIVERED else None,
                attempted_at=now,
            )
            db2.add(attempt)

            rec2.provider = result.provider
            if result.provider_message_id:
                rec2.provider_message_id = result.provider_message_id
            if result.status == NotificationStatus.DELIVERED:
                rec2.status = NotificationStatus.DELIVERED
                rec2.sent_at = rec2.sent_at or now
                rec2.delivered_at = now
                rec2.error_message = None
            elif result.status == NotificationStatus.SENT:
                # Submitted & accepted by provider, awaiting receipt webhook confirmation
                rec2.status = NotificationStatus.SENT
                rec2.sent_at = now
                rec2.error_message = safe_err if result.is_mock_or_unverified else None
            else:
                rec2.error_message = safe_err
                if attempt_no >= int(rec2.max_attempts or 4):
                    rec2.status = NotificationStatus.DEAD_LETTERED
                    rec2.dead_lettered_at = now
                    db2.add(
                        OperationalException(
                            organization_id=rec2.organization_id,
                            branch_id=rec2.branch_id,
                            parcel_id=rec2.parcel_id,
                            exception_type="NOTIFICATION_DELIVERY_FAILED",
                            severity="HIGH",
                            status="OPEN",
                            dedup_key=f"notif-dlq:{rec2.id}",
                            title=f"Notification #{rec2.id} dead-lettered",
                            description=f"Delivery failed after {attempt_no} attempts: {safe_err or 'Unknown error'}",
                        )
                    )
                else:
                    delay_s = min(300.0, (3 ** attempt_no) + random.uniform(0.5, 2.5))
                    rec2.status = NotificationStatus.RETRY_SCHEDULED
                    rec2.next_retry_at = now + timedelta(seconds=delay_s)

            db2.commit()
            return {"notification_id": rec2.id, "status": rec2.status.value, "provider": rec2.provider.value}
        finally:
            db2.close()

    @staticmethod
    def confirm_delivery_receipt(
        db: Session,
        *,
        provider: str,
        provider_message_id: str,
        delivery_state: str = "DELIVERED",
        error_detail: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Mark provider-accepted notification as DELIVERED (or FAILED) upon verified webhook receipt."""
        rec = (
            db.query(NotificationRecord)
            .filter(NotificationRecord.provider_message_id == provider_message_id.strip())
            .first()
        )
        if not rec:
            return {"matched": False}
        now = datetime.now(timezone.utc)
        upper_state = delivery_state.strip().upper()
        if upper_state == "DELIVERED":
            rec.status = NotificationStatus.DELIVERED
            rec.delivered_at = now
            record_provider_outcome(db, provider_name=provider.upper(), success=True, delivered=True, now_utc=now)
        else:
            rec.status = NotificationStatus.FAILED
            rec.error_message = redact_sensitive_text(error_detail or "Provider delivery failure receipt")
            record_provider_outcome(
                db, provider_name=provider.upper(), success=False, error_detail=rec.error_message, now_utc=now
            )
        db.commit()
        return {"matched": True, "notification_id": rec.id, "status": rec.status.value}
