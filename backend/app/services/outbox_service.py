"""Transactional outbox writer, SKIP LOCKED publisher, exponential backoff, DLQ replay & retention cleanup."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import random
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.reliability import DomainOutboxEvent, PlatformBackgroundJob
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
from app.services.domain_events import build_domain_event_envelope

logger = logging.getLogger(__name__)


def _to_utc(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class OutboxService:
    """Guarantees at-least-once post-commit publication of domain events written in operational transactions."""

    @staticmethod
    def enqueue(
        db: Session,
        *,
        event_type: str,
        aggregate_type: str,
        aggregate_id: str | int,
        organization_id: Optional[int] = None,
        branch_id: Optional[int] = None,
        target_user_id: Optional[int] = None,
        tracking_number: Optional[str] = None,
        correlation_id: Optional[str] = None,
        actor_user_id: Optional[int] = None,
        idempotency_key: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        enqueue_notification_job: bool = False,
        enqueue_webhook_job: bool = False,
    ) -> DomainOutboxEvent:
        """
        Insert a versioned domain outbox record in the current transaction (does NOT commit).
        If the business transaction rolls back, this outbox event rolls back atomically.
        """
        if idempotency_key:
            existing = (
                db.query(DomainOutboxEvent)
                .filter(DomainOutboxEvent.idempotency_key == idempotency_key)
                .first()
            )
            if existing:
                return existing

        event_id = f"evt_{uuid.uuid4().hex}"
        now = datetime.now(timezone.utc)
        envelope = build_domain_event_envelope(
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            organization_id=organization_id,
            branch_id=branch_id,
            actor_user_id=actor_user_id,
            correlation_id=correlation_id,
            idempotency_key=idempotency_key,
            payload=payload,
            event_id=event_id,
            occurred_at=now,
        )
        clean_tn = tracking_number.strip().upper() if tracking_number else None
        row = DomainOutboxEvent(
            event_id=event_id,
            event_type=event_type,
            schema_version="1.0",
            aggregate_type=aggregate_type,
            aggregate_id=str(aggregate_id),
            organization_id=organization_id,
            branch_id=branch_id,
            target_user_id=target_user_id,
            tracking_number=clean_tn,
            correlation_id=envelope["correlation_id"],
            actor_user_id=actor_user_id,
            idempotency_key=idempotency_key,
            payload_json=json.dumps(envelope),
            status="PENDING",
            next_attempt_at=now,
            created_at=now,
        )
        bind = db.get_bind()
        is_pg = bind is not None and bind.dialect.name == "postgresql"
        try:
            if is_pg and idempotency_key:
                # On SQLite, RELEASE SAVEPOINT commits immediately when no explicit BEGIN preceded it.
                with db.begin_nested():
                    db.add(row)
                    db.flush()
            else:
                db.add(row)
                db.flush()
        except IntegrityError:
            if idempotency_key:
                if is_pg:
                    existing = (
                        db.query(DomainOutboxEvent)
                        .filter(DomainOutboxEvent.idempotency_key == idempotency_key)
                        .first()
                    )
                    if existing:
                        return existing
            raise

        if enqueue_notification_job:
            notif_job_key = f"notif:{idempotency_key or event_id}"
            existing_job = (
                db.query(PlatformBackgroundJob)
                .filter(PlatformBackgroundJob.idempotency_key == notif_job_key)
                .first()
            )
            if not existing_job:
                db.add(
                    PlatformBackgroundJob(
                        job_type="EVENT_NOTIFICATION_DISPATCH",
                        priority=2,
                        organization_id=organization_id,
                        branch_id=branch_id,
                        parcel_id=int(aggregate_id) if aggregate_type == "PARCEL" and str(aggregate_id).isdigit() else None,
                        payload_json=json.dumps({"outbox_id": row.id, "envelope": envelope}),
                        status="QUEUED",
                        scheduled_at=now,
                        idempotency_key=notif_job_key,
                    )
                )

        if enqueue_webhook_job and organization_id is not None:
            wh_job_key = f"wh:{idempotency_key or event_id}"
            existing_wh = (
                db.query(PlatformBackgroundJob)
                .filter(PlatformBackgroundJob.idempotency_key == wh_job_key)
                .first()
            )
            if not existing_wh:
                db.add(
                    PlatformBackgroundJob(
                        job_type="WEBHOOK_DELIVERY",
                        priority=4,
                        organization_id=organization_id,
                        branch_id=branch_id,
                        parcel_id=int(aggregate_id) if aggregate_type == "PARCEL" and str(aggregate_id).isdigit() else None,
                        payload_json=json.dumps({"event_type": event_type, "envelope": envelope}),
                        status="QUEUED",
                        scheduled_at=now,
                        idempotency_key=wh_job_key,
                    )
                )

        return row

    @classmethod
    def claim_and_publish_batch(
        cls,
        db: Session,
        *,
        worker_id: str = "outbox-publisher",
        batch_size: int = 50,
        lease_seconds: int = 30,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, int]:
        """Recover expired leases, claim pending/retryable outbox rows atomically, and fan out post-commit."""
        now = _to_utc(now_utc)
        lease_until = now + timedelta(seconds=max(5, lease_seconds))

        # 1. Recover abandoned claims
        stale = (
            db.query(DomainOutboxEvent)
            .filter(
                DomainOutboxEvent.status == "CLAIMED",
                DomainOutboxEvent.lease_expires_at.isnot(None),
                DomainOutboxEvent.lease_expires_at < now,
            )
            .all()
        )
        for ev in stale:
            ev.status = "RETRY_SCHEDULED" if int(ev.attempt_count or 0) < int(ev.max_attempts or 6) else "DEAD_LETTERED"
            if ev.status == "DEAD_LETTERED":
                ev.dead_lettered_at = now
                ev.last_error = "Exceeded max attempts after expired claim leases"
            ev.claimed_by = None
            ev.lease_expires_at = None
        if stale:
            db.commit()

        q = (
            db.query(DomainOutboxEvent)
            .filter(
                DomainOutboxEvent.status.in_(["PENDING", "RETRY_SCHEDULED"]),
                DomainOutboxEvent.next_attempt_at <= now,
            )
            .order_by(DomainOutboxEvent.id.asc())
            .limit(max(1, min(batch_size, 200)))
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)

        rows = q.all()
        if not rows:
            return {"claimed": 0, "published": 0, "retried": 0, "dead_lettered": 0}

        for r in rows:
            r.status = "CLAIMED"
            r.claimed_by = worker_id
            r.claimed_at = now
            r.lease_expires_at = lease_until
            r.attempt_count = int(r.attempt_count or 0) + 1
        db.commit()

        published = 0
        retried = 0
        dead_lettered = 0
        for r in rows:
            try:
                envelope = json.loads(r.payload_json)
                envelope["sequence_id"] = r.id
                envelope["type"] = r.event_type
                cls._fan_out_live_sse(r, envelope)
                r.status = "PUBLISHED"
                r.published_at = now
                r.lease_expires_at = None
                db.commit()
                published += 1
            except Exception as exc:
                logger.warning("Outbox event #%s publication failed: %s", r.id, exc)
                db.rollback()
                reload_r = db.query(DomainOutboxEvent).filter(DomainOutboxEvent.id == r.id).first()
                if reload_r:
                    reload_r.last_error = str(exc)[:500]
                    reload_r.lease_expires_at = None
                    if int(reload_r.attempt_count or 0) < int(reload_r.max_attempts or 6):
                        delay_s = min(300.0, (2 ** int(reload_r.attempt_count or 1)) + random.uniform(0.1, 1.5))
                        reload_r.status = "RETRY_SCHEDULED"
                        reload_r.next_attempt_at = now + timedelta(seconds=delay_s)
                        retried += 1
                    else:
                        reload_r.status = "DEAD_LETTERED"
                        reload_r.dead_lettered_at = now
                        dead_lettered += 1
                    db.commit()

        return {
            "claimed": len(rows),
            "published": published,
            "retried": retried,
            "dead_lettered": dead_lettered,
        }

    @staticmethod
    def _fan_out_live_sse(row: DomainOutboxEvent, envelope: Dict[str, Any]) -> None:
        """Broadcast committed domain event across Redis Pub/Sub & local subscriber queues."""
        if row.tracking_number:
            sanitized_customer = {
                "event_id": envelope.get("event_id"),
                "sequence_id": row.id,
                "type": row.event_type,
                "event_type": row.event_type,
                "tracking_number": row.tracking_number,
                "timestamp": envelope.get("timestamp"),
                "payload": envelope.get("payload", {}),
            }
            milestone_broadcaster.broadcast(row.tracking_number, sanitized_customer)

        if row.target_user_id:
            route_event_broadcaster.broadcast_user(
                int(row.target_user_id),
                row.event_type,
                envelope,
                sequence_id=row.id,
            )

        if row.organization_id:
            route_event_broadcaster.broadcast_fleet(
                int(row.organization_id),
                row.event_type,
                envelope,
                sequence_id=row.id,
            )

    @staticmethod
    def replay_event(db: Session, outbox_id: int) -> Dict[str, Any]:
        """Authorized replay for FAILED/DEAD_LETTERED outbox events."""
        row = db.query(DomainOutboxEvent).filter(DomainOutboxEvent.id == outbox_id).first()
        if not row:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outbox event not found")
        row.status = "PENDING"
        row.attempt_count = 0
        row.dead_lettered_at = None
        row.last_error = None
        row.next_attempt_at = datetime.now(timezone.utc)
        db.commit()
        return {"id": row.id, "event_id": row.event_id, "status": row.status}

    @staticmethod
    def cleanup_processed(
        db: Session,
        *,
        older_than_days: int = 30,
        dry_run: bool = True,
    ) -> Dict[str, Any]:
        """Retention cleanup for published outbox events older than configured policy window."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, older_than_days))
        q = db.query(DomainOutboxEvent).filter(
            DomainOutboxEvent.status == "PUBLISHED",
            DomainOutboxEvent.published_at.isnot(None),
            DomainOutboxEvent.published_at < cutoff,
        )
        matched = q.count()
        deleted = 0
        if not dry_run and matched > 0:
            deleted = int(q.delete(synchronize_session=False) or 0)
            db.commit()
        return {"dry_run": dry_run, "matched": matched, "deleted": deleted, "cutoff": cutoff.isoformat()}
