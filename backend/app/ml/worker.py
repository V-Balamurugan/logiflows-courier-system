"""Durable DB-backed worker processing queued ML training, monitoring & batch scoring jobs."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import uuid
from typing import Dict, Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.monitoring import compute_and_record_monitoring_snapshot
from app.ml.training import execute_training_run
from app.models.ml import MLBackgroundJob, MLTrainingRun
from app.models.user import User

logger = logging.getLogger(__name__)


class MLWorker:
    """
    Reuses the existing worker execution cadence with lease acquisition (`SKIP LOCKED` on PostgreSQL)
    and abandoned-lease recovery for ML training, batch recalculation & MLOps monitoring sweeps.
    """

    @staticmethod
    def enqueue_training_job(
        db: Session,
        *,
        training_run: MLTrainingRun,
        payload: Dict[str, object],
    ) -> MLBackgroundJob:
        job = MLBackgroundJob(
            training_run_id=training_run.id,
            organization_id=training_run.organization_id,
            job_type="TRAIN_SUITE",
            payload_json=json.dumps(payload),
            status="QUEUED",
            scheduled_at=datetime.now(timezone.utc),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

    @staticmethod
    def claim_next_job(
        db: Session,
        worker_id: str,
        *,
        lease_seconds: int = 300,
        now_utc: Optional[datetime] = None,
    ) -> Optional[MLBackgroundJob]:
        now = now_utc or datetime.now(timezone.utc)
        abandoned = (
            db.query(MLBackgroundJob)
            .filter(
                MLBackgroundJob.status == "CLAIMED",
                MLBackgroundJob.lease_expires_at.isnot(None),
                MLBackgroundJob.lease_expires_at < now,
            )
            .all()
        )
        for job in abandoned:
            if int(job.attempt_count or 0) < int(job.max_attempts or 3):
                job.status = "QUEUED"
                job.claimed_by = None
                job.lease_expires_at = None
            else:
                job.status = "FAILED"
                job.last_error = "ML job exceeded max retry attempts"
        if abandoned:
            db.commit()

        q = (
            db.query(MLBackgroundJob)
            .filter(MLBackgroundJob.status == "QUEUED", MLBackgroundJob.scheduled_at <= now)
            .order_by(MLBackgroundJob.scheduled_at.asc(), MLBackgroundJob.id.asc())
        )
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)

        job = q.first()
        if not job:
            return None

        job.status = "CLAIMED"
        job.claimed_by = worker_id
        job.claimed_at = now
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        job.attempt_count = int(job.attempt_count or 0) + 1
        db.commit()
        db.refresh(job)
        return job

    @classmethod
    def run_once(
        cls,
        db: Session,
        *,
        worker_id: Optional[str] = None,
        max_jobs: int = 5,
    ) -> Dict[str, int]:
        """Claim and execute up to `max_jobs` queued ML background jobs cleanly."""
        if not settings.ML_ENABLED:
            return {"processed": 0, "failed": 0}

        wid = worker_id or f"ml-worker-{uuid.uuid4().hex[:8]}"
        processed = 0
        failed = 0

        for _ in range(max_jobs):
            job = cls.claim_next_job(db, wid)
            if not job:
                break
            try:
                payload = json.loads(job.payload_json) if job.payload_json else {}
                if job.job_type == "TRAIN_SUITE" and job.training_run_id:
                    actor = (
                        db.query(User).filter(User.id == payload.get("actor_id")).first()
                        if payload.get("actor_id")
                        else None
                    )
                    execute_training_run(
                        db,
                        training_run_id=job.training_run_id,
                        actor=actor,
                        allow_synthetic_fallback=bool(payload.get("allow_synthetic_fallback", False)),
                        synthetic_shipment_count=int(payload.get("synthetic_shipment_count", 5000)),
                        allow_cross_company=bool(payload.get("allow_cross_company", False)),
                        auto_activate_if_better=bool(payload.get("auto_activate_if_better", False)),
                    )
                elif job.job_type == "MONITORING_SWEEP":
                    compute_and_record_monitoring_snapshot(
                        db, organization_id=job.organization_id, persist=True
                    )
                job.status = "COMPLETED"
                db.commit()
                processed += 1
            except Exception as exc:
                logger.exception("MLBackgroundJob #%s failed: %s", job.id, exc)
                db.rollback()
                reload_j = db.query(MLBackgroundJob).filter(MLBackgroundJob.id == job.id).first()
                if reload_j:
                    reload_j.last_error = str(exc)[:500]
                    if int(reload_j.attempt_count or 0) < int(reload_j.max_attempts or 3):
                        reload_j.status = "QUEUED"
                        reload_j.scheduled_at = datetime.now(timezone.utc) + timedelta(seconds=15)
                        reload_j.lease_expires_at = None
                    else:
                        reload_j.status = "FAILED"
                    db.commit()
                failed += 1

        return {"processed": processed, "failed": failed}
