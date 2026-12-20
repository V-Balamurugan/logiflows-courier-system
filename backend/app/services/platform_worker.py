"""Unified durable SKIP LOCKED background worker for outbox, notifications, webhooks, escalation, ETA & cleanup."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
import random
import socket
import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import SessionLocal
from app.models.auto_dispatch import DispatchPolicy
from app.models.lifecycle import OperationalException
from app.models.parcel import Parcel
from app.models.reliability import PlatformBackgroundJob, WorkerHeartbeat
from app.services.notification_hub import NotificationHub
from app.services.outbox_service import OutboxService
from app.services.routing.osrm import OSRMAdapter

logger = logging.getLogger(__name__)


def _to_utc(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class PlatformWorker:
    """
    Coordinates durable `platform_background_jobs`, outbox publication, GPFD dispatch waves,
    ML worker execution, stale GPS exception checks, and retention dry-runs.
    """

    @staticmethod
    def record_heartbeat(
        db: Session,
        *,
        worker_id: str,
        worker_type: str = "PLATFORM",
        processed_delta: int = 0,
        failed_delta: int = 0,
        last_job_id: Optional[int] = None,
        status: str = "ALIVE",
        now_utc: Optional[datetime] = None,
    ) -> WorkerHeartbeat:
        now = _to_utc(now_utc)
        hb = db.query(WorkerHeartbeat).filter(WorkerHeartbeat.worker_id == worker_id).first()
        if not hb:
            hb = WorkerHeartbeat(
                worker_id=worker_id,
                worker_type=worker_type,
                hostname=socket.gethostname()[:120],
                pid=os.getpid(),
                status=status,
                processed_count=processed_delta,
                failed_count=failed_delta,
                last_job_id=last_job_id,
                last_heartbeat_at=now,
                started_at=now,
            )
            db.add(hb)
        else:
            hb.status = status
            hb.processed_count = int(hb.processed_count or 0) + processed_delta
            hb.failed_count = int(hb.failed_count or 0) + failed_delta
            if last_job_id is not None:
                hb.last_job_id = last_job_id
            hb.last_heartbeat_at = now
        db.commit()
        return hb

    @staticmethod
    def claim_next_job(
        db: Session,
        worker_id: str,
        *,
        lease_seconds: int = 30,
        now_utc: Optional[datetime] = None,
    ) -> Optional[PlatformBackgroundJob]:
        now = _to_utc(now_utc)

        # Recover stuck/crashed worker leases cleanly before claiming
        abandoned = (
            db.query(PlatformBackgroundJob)
            .filter(
                PlatformBackgroundJob.status == "CLAIMED",
                PlatformBackgroundJob.lease_expires_at.isnot(None),
                PlatformBackgroundJob.lease_expires_at < now,
            )
            .all()
        )
        for j in abandoned:
            if int(j.attempt_count or 0) < int(j.max_attempts or 5):
                j.status = "QUEUED"
                j.claimed_by = None
                j.lease_expires_at = None
                j.last_error = "Recovered expired worker lease"
            else:
                j.status = "DEAD_LETTERED"
                j.dead_letter_reason = "Exceeded max retry attempts after lease expiration"
                j.lease_expires_at = None
        if abandoned:
            db.commit()

        q = (
            db.query(PlatformBackgroundJob)
            .filter(
                PlatformBackgroundJob.status == "QUEUED",
                PlatformBackgroundJob.scheduled_at <= now,
            )
            .order_by(
                PlatformBackgroundJob.priority.asc(),
                PlatformBackgroundJob.scheduled_at.asc(),
                PlatformBackgroundJob.id.asc(),
            )
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)

        job = q.first()
        if not job:
            return None

        ttl = max(5, int(job.timeout_seconds or lease_seconds))
        job.status = "CLAIMED"
        job.claimed_by = worker_id
        job.claimed_at = now
        job.lease_expires_at = now + timedelta(seconds=ttl)
        job.attempt_count = int(job.attempt_count or 0) + 1
        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def _execute_job(job: PlatformBackgroundJob, now: datetime) -> None:
        """Execute a claimed job outside long locks (external HTTP happens in isolated adapter sessions)."""
        payload = json.loads(job.payload_json or "{}")
        jtype = str(job.job_type or "").upper()

        if jtype == "EVENT_NOTIFICATION_DISPATCH":
            db = SessionLocal()
            try:
                envelope = payload.get("envelope") or payload
                NotificationHub.enqueue_event_notifications(db, envelope)
            finally:
                db.close()

        elif jtype == "NOTIFICATION_DELIVERY":
            nid = int(payload["notification_id"])
            NotificationHub.deliver_notification_by_id(nid, now_utc=now)

        elif jtype == "WEBHOOK_DELIVERY":
            from app.services.webhook_dispatcher import WebhookDispatcher

            WebhookDispatcher.dispatch_for_envelope(
                organization_id=job.organization_id,
                event_type=str(payload.get("event_type", "")),
                envelope=payload.get("envelope") or payload,
            )

        elif jtype == "ETA_RECALCULATION":
            pid = int(payload.get("parcel_id") or job.parcel_id or 0)
            if pid:
                db = SessionLocal()
                try:
                    parcel = db.query(Parcel).filter(Parcel.id == pid).first()
                    if parcel:
                        from app.ml.lifecycle_hooks import safe_handle_parcel_ml_event

                        safe_handle_parcel_ml_event(
                            db,
                            parcel,
                            trigger_event=str(payload.get("trigger_event", "WORKER_ETA_SYNC")),
                            force_recalculate=bool(payload.get("force", True)),
                        )
                finally:
                    db.close()

        elif jtype == "EXCEPTION_DETECTION":
            db = SessionLocal()
            try:
                from app.services.exception_service import ExceptionService

                ExceptionService.sweep_operational_exceptions(db, now_utc=now)
            finally:
                db.close()

        elif jtype == "RETENTION_CLEANUP":
            db = SessionLocal()
            try:
                dry_run = bool(payload.get("dry_run", True))
                OutboxService.cleanup_processed(
                    db, older_than_days=int(settings.RETENTION_OUTBOX_DAYS), dry_run=dry_run
                )
            finally:
                db.close()

        elif jtype == "FINANCE_REMINDERS":
            db = SessionLocal()
            try:
                from app.models.finance import CODCollection

                cutoff = now - timedelta(hours=24)
                overdue_cod = (
                    db.query(CODCollection)
                    .filter(CODCollection.status == "COLLECTED", CODCollection.collected_at < cutoff)
                    .all()
                )
                for cod in overdue_cod:
                    if cod.organization_id:
                        db.add(
                            OperationalException(
                                organization_id=cod.organization_id,
                                branch_id=cod.branch_id,
                                parcel_id=cod.parcel_id,
                                exception_type="COD_REMITTANCE_OVERDUE",
                                severity="MEDIUM",
                                status="OPEN",
                                dedup_key=f"cod-overdue:{cod.id}",
                                title=f"COD {cod.cod_ref} awaiting branch remittance > 24h",
                                description=f"Merchant COD INR {cod.collected_merchant_cod_amount} collected by agent #{cod.collected_by_id} has not been remitted.",
                            )
                        )
                if overdue_cod:
                    db.commit()
            finally:
                db.close()

    @classmethod
    def run_once(
        cls,
        db: Session,
        *,
        worker_id: Optional[str] = None,
        max_jobs: int = 25,
        now_utc: Optional[datetime] = None,
        osrm_adapter: Optional[OSRMAdapter] = None,
        include_dispatch: bool = True,
        include_ml: bool = True,
    ) -> Dict[str, Any]:
        """Run one full deterministic sweep: outbox publication, unified jobs, GPFD waves, ML worker, heartbeat."""
        wid = worker_id or f"platform-worker-{socket.gethostname()[:48]}-{os.getpid()}"
        now = _to_utc(now_utc)

        # 1. Publish pending transactional domain outbox events first
        outbox_stats = OutboxService.claim_and_publish_batch(db, worker_id=wid, batch_size=50, now_utc=now)

        # 2. Process unified priority queue (notifications, webhooks, ETA sync, retention)
        processed = 0
        failed = 0
        last_jid: Optional[int] = None
        for _ in range(max_jobs):
            job = cls.claim_next_job(db, wid, now_utc=now)
            if not job:
                break
            last_jid = job.id
            try:
                cls._execute_job(job, now)
                j_done = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job.id).first()
                if j_done:
                    j_done.status = "COMPLETED"
                    j_done.completed_at = now
                    j_done.lease_expires_at = None
                    db.commit()
                processed += 1
            except Exception as exc:
                logger.exception("PlatformBackgroundJob #%s (%s) failed: %s", job.id, job.job_type, exc)
                db.rollback()
                j_err = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job.id).first()
                if j_err:
                    j_err.last_error = str(exc)[:500]
                    j_err.lease_expires_at = None
                    if int(j_err.attempt_count or 0) < int(j_err.max_attempts or 5):
                        delay_s = min(300.0, (2 ** int(j_err.attempt_count or 1)) + random.uniform(0.2, 1.5))
                        j_err.status = "QUEUED"
                        j_err.scheduled_at = now + timedelta(seconds=delay_s)
                    else:
                        j_err.status = "DEAD_LETTERED"
                        j_err.dead_letter_reason = str(exc)[:500]
                        if j_err.organization_id:
                            db.add(
                                OperationalException(
                                    organization_id=j_err.organization_id,
                                    branch_id=j_err.branch_id,
                                    parcel_id=j_err.parcel_id,
                                    exception_type="WORKER_PROCESSING_FAILED",
                                    severity="HIGH",
                                    status="OPEN",
                                    dedup_key=f"pbj-dlq:{j_err.id}",
                                    title=f"Background job #{j_err.id} ({j_err.job_type}) dead-lettered",
                                    description=str(exc)[:500],
                                )
                            )
                    db.commit()
                failed += 1

        # 3. Delegate to domain GPFD DispatchWorker & MLWorker when enabled AND continuous worker mode active
        dispatch_stats: Dict[str, Any] = {}
        if include_dispatch and settings.worker_supports_continuous_dispatch:
            should_run = (not settings.is_manual_mode) or settings.AUTO_PICKUP_ASSIGNMENT_ENABLED
            if not should_run:
                should_run = (
                    db.query(DispatchPolicy.id).filter(DispatchPolicy.auto_dispatch_enabled == True).first() is not None  # noqa: E712
                )
            if should_run:
                from app.services.gpfd.worker import DispatchWorker

                dispatch_stats = DispatchWorker.run_once(
                    db, worker_id=wid, max_jobs=20, now_utc=now, osrm_adapter=osrm_adapter
                )

        # 3b. Expire stale pending dispatch offers & trigger ready FFD hub batch reservations
        ieloe_sweeps = cls._run_ieloe_maintenance_sweep(db, now_utc=now)

        ml_stats: Dict[str, Any] = {}
        if include_ml and settings.ML_ENABLED:
            from app.ml.worker import MLWorker

            ml_stats = MLWorker.run_once(db, worker_id=wid, max_jobs=2)

        cls.record_heartbeat(
            db,
            worker_id=wid,
            worker_type="PLATFORM",
            processed_delta=processed,
            failed_delta=failed,
            last_job_id=last_jid,
            now_utc=now,
        )

        return {
            "worker_id": wid,
            "outbox": outbox_stats,
            "jobs_processed": processed,
            "jobs_failed": failed,
            "dispatch": dispatch_stats,
            "ieloe": ieloe_sweeps,
            "ml": ml_stats,
        }

    @staticmethod
    def _run_ieloe_maintenance_sweep(db: Session, *, now_utc: datetime) -> Dict[str, int]:
        """Idempotently expire timed-out dispatch offers for wave retry and check ready FFD batches."""
        expired_offers = 0
        batches_evaluated = 0
        try:
            from app.models.auto_dispatch import DispatchOffer, DispatchRequest

            stale_offers = (
                db.query(DispatchOffer)
                .filter(
                    DispatchOffer.offer_status == "PENDING",
                    DispatchOffer.expires_at.isnot(None),
                    DispatchOffer.expires_at < now_utc,
                )
                .limit(50)
                .all()
            )
            touched_req_ids = set()
            for offer in stale_offers:
                offer.offer_status = "EXPIRED"
                offer.closure_reason = "OFFER_TIMEOUT_WORKER"
                offer.closed_at = now_utc
                expired_offers += 1
                touched_req_ids.add(offer.dispatch_request_id)
                OutboxService.enqueue(
                    db,
                    event_type="DISPATCH_OFFER_EXPIRED",
                    aggregate_type="DISPATCH_OFFER",
                    aggregate_id=offer.id,
                    organization_id=offer.organization_id,
                    actor_user_id=offer.agent_user_id,
                    idempotency_key=f"offer-exp:{offer.id}",
                    payload={"offer_id": offer.id, "dispatch_request_id": offer.dispatch_request_id},
                )
            if expired_offers > 0:
                db.flush()
            for rid in touched_req_ids:
                req = db.query(DispatchRequest).filter(DispatchRequest.id == rid).first()
                if req and req.dispatch_status in {"OFFERING", "COLLECTING_RESPONSES"}:
                    pending_left = (
                        db.query(DispatchOffer)
                        .filter(DispatchOffer.dispatch_request_id == rid, DispatchOffer.offer_status == "PENDING")
                        .count()
                    )
                    if pending_left == 0:
                        req.dispatch_status = "RETRY_PENDING"
            if expired_offers > 0:
                db.commit()

            from app.models.linehaul import DispatchBatch
            from app.services.batch_consolidation_service import BatchConsolidationService

            open_batches = (
                db.query(DispatchBatch)
                .filter(DispatchBatch.status.in_(["OPEN", "QUEUED_NO_VEHICLE"]))
                .limit(20)
                .all()
            )
            for batch in open_batches:
                readiness = BatchConsolidationService.evaluate_dispatch_readiness(batch)
                if readiness["ready_for_dispatch"]:
                    batches_evaluated += 1
        except Exception as exc:
            logger.warning("IELOE maintenance sweep skipped safely: %s", exc)
            db.rollback()
        return {"expired_offers": expired_offers, "ready_batches_detected": batches_evaluated}

    @classmethod
    def is_dispatch_worker_ready(cls, db: Session, *, now_utc: Optional[datetime] = None) -> bool:
        """
        Return True only when an execution profile can reliably execute GPFD automatic dispatch
        (either in-process worker or an external Ubuntu/worker node with a fresh heartbeat).
        """
        mode = (settings.BACKGROUND_WORKER_MODE or "in_process").strip().lower()
        if mode in {"disabled", "request_bounded", "cloud_scheduler"}:
            return False
        if mode == "in_process":
            return bool(settings.DISPATCH_ENABLE_BACKGROUND_WORKER or settings.ENVIRONMENT == "test")
        if mode in {"external", "external_worker", "external_ubuntu"}:
            now = _to_utc(now_utc)
            cutoff = now - timedelta(seconds=max(30, int(settings.WORKER_HEARTBEAT_STALE_SECONDS or 90)))
            fresh = (
                db.query(WorkerHeartbeat.id)
                .filter(WorkerHeartbeat.last_heartbeat_at >= cutoff)
                .first()
            )
            return fresh is not None
        return False

    @classmethod
    def run_bounded_noncritical(
        cls,
        db: Session,
        *,
        worker_id: Optional[str] = None,
        max_outbox: int = 10,
        max_jobs: int = 3,
        now_utc: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Execute a fast, bounded request-driven pass for noncritical outbox events and notification jobs
        without running long dispatch waves or blocking ML training loops.
        """
        wid = worker_id or f"request-bounded-{socket.gethostname()[:40]}-{os.getpid()}"
        now = _to_utc(now_utc)
        outbox_stats = OutboxService.claim_and_publish_batch(db, worker_id=wid, batch_size=max_outbox, now_utc=now)
        processed = 0
        failed = 0
        for _ in range(max_jobs):
            job = cls.claim_next_job(db, wid, now_utc=now)
            if not job:
                break
            if str(job.job_type or "").upper() in {"ML_TRAINING", "GPFD_WAVE"}:
                # Never execute heavy jobs inline on a free-tier HTTP request worker
                j_requeue = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job.id).first()
                if j_requeue:
                    j_requeue.status = "QUEUED"
                    j_requeue.lease_expires_at = None
                    db.commit()
                continue
            try:
                cls._execute_job(job, now)
                j_done = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job.id).first()
                if j_done:
                    j_done.status = "COMPLETED"
                    j_done.completed_at = now
                    j_done.lease_expires_at = None
                    db.commit()
                processed += 1
            except Exception as exc:
                db.rollback()
                j_err = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job.id).first()
                if j_err:
                    j_err.last_error = str(exc)[:500]
                    j_err.lease_expires_at = None
                    j_err.status = "QUEUED"
                    db.commit()
                failed += 1
        return {
            "mode": "request_bounded",
            "worker_id": wid,
            "outbox": outbox_stats,
            "jobs_processed": processed,
            "jobs_failed": failed,
        }
