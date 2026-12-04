"""Durable PostgreSQL/SQLite-compatible background worker for GPFD dispatch jobs and outbox publishing."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import uuid
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.auto_dispatch import DispatchJob
from app.services.gpfd.dispatch_service import DispatchService
from app.services.gpfd.presence_service import AgentPresenceService
from app.services.routing.osrm import OSRMAdapter

logger = logging.getLogger(__name__)


class DispatchWorker:
    """
    Processes durable queued DispatchJobs with lease acquisition (`SKIP LOCKED` on PostgreSQL),
    abandoned-lease recovery, and post-commit outbox SSE delivery.
    """

    @staticmethod
    def claim_next_job(
        db: Session,
        worker_id: str,
        lease_seconds: Optional[int] = None,
        now_utc: Optional[datetime] = None,
    ) -> Optional[DispatchJob]:
        now = now_utc or datetime.now(timezone.utc)
        lease_ttl = timedelta(seconds=lease_seconds or settings.DISPATCH_WORKER_LEASE_SECONDS)

        # Recover abandoned jobs whose worker lease expired
        abandoned = (
            db.query(DispatchJob)
            .filter(
                DispatchJob.status == "CLAIMED",
                DispatchJob.lease_expires_at.isnot(None),
                DispatchJob.lease_expires_at < now,
            )
            .all()
        )
        for job in abandoned:
            if int(job.attempt_count or 0) < int(job.max_attempts or 5):
                job.status = "QUEUED"
                job.claimed_by = None
                job.lease_expires_at = None
            else:
                job.status = "FAILED"
                job.last_error = "Exceeded max retry attempts after worker lease expirations"
        if abandoned:
            db.commit()

        query = (
            db.query(DispatchJob)
            .filter(
                DispatchJob.status == "QUEUED",
                DispatchJob.scheduled_at <= now,
            )
            .order_by(DispatchJob.scheduled_at.asc(), DispatchJob.id.asc())
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True)

        job = query.first()
        if not job:
            return None

        job.status = "CLAIMED"
        job.claimed_by = worker_id
        job.claimed_at = now
        job.lease_expires_at = now + lease_ttl
        job.attempt_count = int(job.attempt_count or 0) + 1
        db.commit()
        db.refresh(job)
        return job

    @classmethod
    def run_once(
        cls,
        db: Session,
        worker_id: Optional[str] = None,
        max_jobs: int = 20,
        now_utc: Optional[datetime] = None,
        osrm_adapter: Optional[OSRMAdapter] = None,
    ) -> Dict[str, int]:
        """Claim and execute up to `max_jobs` ready dispatch jobs deterministically."""
        wid = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        now = now_utc or datetime.now(timezone.utc)

        # Sweep stale agent heartbeats cleanly using global timeout
        pol = DispatchService.ensure_platform_policy(db)
        expired_agents = AgentPresenceService.expire_stale_heartbeats(
            db, heartbeat_timeout_seconds=int(pol.heartbeat_timeout_seconds or 180), now_utc=now
        )

        processed = 0
        failed = 0
        for _ in range(max_jobs):
            job = cls.claim_next_job(db, wid, now_utc=now)
            if not job:
                break
            try:
                if job.job_type in {"DISPATCH_WAVE", "SCHEDULED_ACTIVATION"}:
                    DispatchService.execute_dispatch_wave(
                        db, job.dispatch_request_id, osrm_adapter=osrm_adapter, now_utc=now
                    )
                elif job.job_type == "FINALIZE_WAVE":
                    DispatchService.finalize_dispatch_wave(
                        db, job.dispatch_request_id, now_utc=now, osrm_adapter=osrm_adapter
                    )
                job.status = "COMPLETED"
                db.commit()
                processed += 1
            except Exception as exc:
                logger.exception("DispatchJob #%s failed: %s", job.id, exc)
                db.rollback()
                j_reload = db.query(DispatchJob).filter(DispatchJob.id == job.id).first()
                if j_reload:
                    j_reload.last_error = str(exc)[:500]
                    if int(j_reload.attempt_count or 0) < int(j_reload.max_attempts or 5):
                        j_reload.status = "QUEUED"
                        j_reload.scheduled_at = now + timedelta(seconds=min(30, 3 * j_reload.attempt_count))
                        j_reload.lease_expires_at = None
                    else:
                        j_reload.status = "FAILED"
                    db.commit()
                failed += 1

        published = DispatchService.publish_pending_outbox(db)
        return {
            "processed": processed,
            "failed": failed,
            "expired_agents": expired_agents,
            "outbox_published": published,
        }
