"""Phase 17 reliability, system health telemetry, transactional outbox, worker, exception & inbound n8n APIs."""
from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.dependencies.auth_deps import require_branch_manager_or_higher, require_org_admin
from app.integrations.firebase_admin import get_firebase_status
from app.models.auto_dispatch import DispatchJob, DispatchRequest
from app.models.dispatch_network import AgentPresence
from app.models.enums import NotificationStatus, UserRole
from app.models.lifecycle import OperationalException
from app.models.notification import NotificationRecord
from app.models.reliability import (
    DomainOutboxEvent,
    NotificationProviderHealth,
    PlatformBackgroundJob,
    WebhookReplayNonce,
    WorkerHeartbeat,
)
from app.models.user import User
from app.services.broadcaster import route_event_broadcaster
from app.services.exception_service import ExceptionService
from app.services.notification_hub import NotificationHub
from app.services.outbox_service import OutboxService
from app.services.platform_worker import PlatformWorker
from app.services.routing.engine import RoutingEngine
from app.services.webhook_dispatcher import WebhookDispatcher

router = APIRouter(tags=["System Reliability & Operations"])


class ExceptionResolveRequest(BaseModel):
    resolution_notes: str = Field(..., min_length=3, max_length=1000)
    status: str = Field("RESOLVED", pattern="^(RESOLVED|INVESTIGATING|DISMISSED)$")


class RetentionCleanupRequest(BaseModel):
    dry_run: bool = True
    outbox_days: Optional[int] = Field(None, ge=1, le=365)
    jobs_days: Optional[int] = Field(None, ge=1, le=365)
    nonces_hours: int = Field(24, ge=1, le=720)


@router.get("/system/health-metrics", response_model=Dict[str, Any])
def get_system_health_metrics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """
    Authorized real-time operational & infrastructure health metrics derived strictly from persisted tables and probes.
    """
    now = datetime.now(timezone.utc)
    db_ok = False
    db_latency_ms = 0.0
    try:
        t0 = datetime.now(timezone.utc)
        db.execute(text("SELECT 1"))
        db_latency_ms = round((datetime.now(timezone.utc) - t0).total_seconds() * 1000.0, 2)
        db_ok = True
    except Exception:
        db_ok = False

    redis_status = "not_configured"
    if settings.REDIS_URL:
        try:
            import redis as sync_redis

            rc = sync_redis.from_url(settings.REDIS_URL, socket_timeout=1.0)
            redis_status = "connected" if rc.ping() else "unavailable"
        except Exception:
            redis_status = "unavailable"

    is_super = current_user.role == UserRole.SUPER_ADMIN
    org_scope = None if is_super else current_user.organization_id

    hb_cutoff = now - timedelta(seconds=60)
    workers = db.query(WorkerHeartbeat).order_by(WorkerHeartbeat.last_heartbeat_at.desc()).limit(25).all()
    alive_workers = sum(
        1
        for w in workers
        if (w.last_heartbeat_at.replace(tzinfo=timezone.utc) if w.last_heartbeat_at.tzinfo is None else w.last_heartbeat_at)
        >= hb_cutoff
    )

    pbq = db.query(PlatformBackgroundJob)
    djq = db.query(DispatchJob)
    obq = db.query(DomainOutboxEvent)
    nfq = db.query(NotificationRecord)
    drq = db.query(DispatchRequest)
    exq = db.query(OperationalException)
    apq = db.query(AgentPresence)
    if org_scope is not None:
        pbq = pbq.filter(PlatformBackgroundJob.organization_id == org_scope)
        obq = obq.filter(DomainOutboxEvent.organization_id == org_scope)
        nfq = nfq.filter(NotificationRecord.organization_id == org_scope)
        drq = drq.filter(DispatchRequest.organization_id == org_scope)
        exq = exq.filter(OperationalException.organization_id == org_scope)
        apq = apq.filter(AgentPresence.organization_id == org_scope)

    queued_platform_jobs = pbq.filter(PlatformBackgroundJob.status == "QUEUED").count()
    dlq_platform_jobs = pbq.filter(PlatformBackgroundJob.status == "DEAD_LETTERED").count()
    oldest_job = pbq.filter(PlatformBackgroundJob.status == "QUEUED").order_by(PlatformBackgroundJob.scheduled_at.asc()).first()
    oldest_pending_job_age_seconds = 0.0
    if oldest_job and oldest_job.scheduled_at:
        sched = (
            oldest_job.scheduled_at.replace(tzinfo=timezone.utc)
            if oldest_job.scheduled_at.tzinfo is None
            else oldest_job.scheduled_at
        )
        oldest_pending_job_age_seconds = max(0.0, round((now - sched).total_seconds(), 1))

    queued_dispatch_jobs = djq.filter(DispatchJob.status == "QUEUED").count()
    pending_outbox = obq.filter(DomainOutboxEvent.status.in_(["PENDING", "RETRY_SCHEDULED"])).count()
    dlq_outbox = obq.filter(DomainOutboxEvent.status == "DEAD_LETTERED").count()

    notif_delivered = nfq.filter(NotificationRecord.status == NotificationStatus.DELIVERED).count()
    notif_sent = nfq.filter(NotificationRecord.status == NotificationStatus.SENT).count()
    notif_failed = nfq.filter(
        NotificationRecord.status.in_([NotificationStatus.FAILED, NotificationStatus.DEAD_LETTERED])
    ).count()

    escalations = drq.filter(DispatchRequest.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED").count()
    open_exceptions = exq.filter(OperationalException.status == "OPEN").count()

    fresh_cutoff = now - timedelta(seconds=int(settings.STALE_GPS_THRESHOLD_SECONDS or 120))
    online_agents = apq.filter(AgentPresence.is_online == True).count()  # noqa: E712
    fresh_gps_agents = apq.filter(AgentPresence.is_online == True, AgentPresence.last_gps_at >= fresh_cutoff).count()  # noqa: E712

    from app.ml.registry import get_active_model

    providers_health = RoutingEngine.get_providers_health()
    eta_model = get_active_model(db, task_type="END_TO_END_ETA", organization_id=org_scope)
    delay_model = get_active_model(db, task_type="DELAY_CLASSIFICATION", organization_id=org_scope)
    providers = db.query(NotificationProviderHealth).all()

    return {
        "timestamp": now.isoformat(),
        "workflow_mode": "manual" if settings.is_manual_mode else "auto",
        "api": {"status": "healthy" if db_ok else "degraded", "database_latency_ms": db_latency_ms},
        "database": {"connected": db_ok, "latency_ms": db_latency_ms},
        "redis": {"status": redis_status},
        "workers": {
            "total_registered": len(workers),
            "alive_last_60s": alive_workers,
            "nodes": [
                {
                    "worker_id": w.worker_id,
                    "worker_type": w.worker_type,
                    "hostname": w.hostname,
                    "pid": w.pid,
                    "status": w.status,
                    "processed_count": w.processed_count,
                    "failed_count": w.failed_count,
                    "last_heartbeat_at": w.last_heartbeat_at.isoformat() if w.last_heartbeat_at else None,
                }
                for w in workers[:10]
            ],
        },
        "queues": {
            "platform_jobs_queued": queued_platform_jobs,
            "platform_jobs_dead_lettered": dlq_platform_jobs,
            "dispatch_jobs_queued": queued_dispatch_jobs,
            "oldest_pending_job_age_seconds": oldest_pending_job_age_seconds,
            "outbox_pending_or_retry": pending_outbox,
            "outbox_dead_lettered": dlq_outbox,
        },
        "notifications": {
            "delivered": notif_delivered,
            "sent_unconfirmed": notif_sent,
            "failed_or_dead_lettered": notif_failed,
            "providers": [
                {
                    "provider_name": p.provider_name,
                    "circuit_state": p.circuit_state,
                    "failure_count": p.failure_count,
                    "total_sent": p.total_sent,
                    "total_delivered": p.total_delivered,
                    "total_failed": p.total_failed,
                    "last_error": p.last_error,
                }
                for p in providers
            ],
        },
        "sse": {"active_local_connections": route_event_broadcaster.active_connections},
        "dispatch": {"escalated_manual_fallback_count": escalations},
        "gps": {"online_agents": online_agents, "fresh_gps_agents": fresh_gps_agents},
        "routing_provider": providers_health,
        "ml": {
            "enabled": settings.ML_ENABLED,
            "eta_engine": eta_model.model_version if eta_model else "DETERMINISTIC_BASELINE_V1",
            "delay_engine": delay_model.model_version if delay_model else "HEURISTIC_BASELINE",
        },
        "exceptions": {"open_count": open_exceptions},
        "firebase": get_firebase_status(),
        "background_worker_mode": (settings.BACKGROUND_WORKER_MODE or "in_process").strip().lower(),
        "worker_available": PlatformWorker.is_dispatch_worker_ready(db, now_utc=now),
        "delayed_jobs_count": queued_platform_jobs + queued_dispatch_jobs + pending_outbox,
    }


@router.get("/system/outbox", response_model=Dict[str, Any])
def list_outbox_events(
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    q = db.query(DomainOutboxEvent)
    if current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(DomainOutboxEvent.organization_id == current_user.organization_id)
    if status_filter:
        q = q.filter(DomainOutboxEvent.status == status_filter.strip().upper())
    total = q.count()
    rows = q.order_by(DomainOutboxEvent.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "events": [
            {
                "id": r.id,
                "event_id": r.event_id,
                "event_type": r.event_type,
                "schema_version": r.schema_version,
                "aggregate_type": r.aggregate_type,
                "aggregate_id": r.aggregate_id,
                "organization_id": r.organization_id,
                "tracking_number": r.tracking_number,
                "status": r.status,
                "attempt_count": r.attempt_count,
                "last_error": r.last_error,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/system/outbox/{outbox_id}/replay", response_model=Dict[str, Any])
def replay_outbox_event(
    outbox_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    row = db.query(DomainOutboxEvent).filter(DomainOutboxEvent.id == outbox_id).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Outbox event not found")
    if current_user.role != UserRole.SUPER_ADMIN and row.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company outbox replay denied")
    return OutboxService.replay_event(db, outbox_id)


@router.get("/system/jobs", response_model=Dict[str, Any])
def list_platform_jobs(
    status_filter: Optional[str] = Query(None, alias="status"),
    job_type: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    q = db.query(PlatformBackgroundJob)
    if current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(PlatformBackgroundJob.organization_id == current_user.organization_id)
    if status_filter:
        q = q.filter(PlatformBackgroundJob.status == status_filter.strip().upper())
    if job_type:
        q = q.filter(PlatformBackgroundJob.job_type == job_type.strip().upper())
    total = q.count()
    rows = q.order_by(PlatformBackgroundJob.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "jobs": [
            {
                "id": j.id,
                "job_type": j.job_type,
                "priority": j.priority,
                "organization_id": j.organization_id,
                "parcel_id": j.parcel_id,
                "status": j.status,
                "attempt_count": j.attempt_count,
                "max_attempts": j.max_attempts,
                "last_error": j.last_error,
                "dead_letter_reason": j.dead_letter_reason,
                "scheduled_at": j.scheduled_at.isoformat() if j.scheduled_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            }
            for j in rows
        ],
    }


@router.post("/system/jobs/{job_id}/retry", response_model=Dict[str, Any])
def retry_platform_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    job = db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == job_id).first()
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Background job not found")
    if current_user.role != UserRole.SUPER_ADMIN and job.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-company job retry denied")
    job.status = "QUEUED"
    job.attempt_count = 0
    job.dead_letter_reason = None
    job.last_error = None
    job.lease_expires_at = None
    job.scheduled_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": job.id, "status": job.status}


@router.post("/system/workers/run-once", response_model=Dict[str, Any])
def trigger_worker_once(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    if current_user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin may manually tick platform worker")
    return PlatformWorker.run_once(db, max_jobs=20)


@router.post("/system/retention/cleanup", response_model=Dict[str, Any])
def run_retention_cleanup(
    req: RetentionCleanupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Non-destructive dry-run or authorized retention purge (never deletes custody, POD, invoice or audit history)."""
    if current_user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Super Admin authorization required for retention cleanup")

    outbox_res = OutboxService.cleanup_processed(
        db, older_than_days=req.outbox_days or settings.RETENTION_OUTBOX_DAYS, dry_run=req.dry_run
    )
    job_cutoff = datetime.now(timezone.utc) - timedelta(days=req.jobs_days or settings.RETENTION_JOBS_DAYS)
    job_q = db.query(PlatformBackgroundJob).filter(
        PlatformBackgroundJob.status == "COMPLETED",
        PlatformBackgroundJob.completed_at.isnot(None),
        PlatformBackgroundJob.completed_at < job_cutoff,
    )
    jobs_matched = job_q.count()
    jobs_deleted = 0
    if not req.dry_run and jobs_matched > 0:
        jobs_deleted = int(job_q.delete(synchronize_session=False) or 0)

    nonce_cutoff = datetime.now(timezone.utc) - timedelta(hours=req.nonces_hours)
    nonce_q = db.query(WebhookReplayNonce).filter(WebhookReplayNonce.expires_at < nonce_cutoff)
    nonces_matched = nonce_q.count()
    nonces_deleted = 0
    if not req.dry_run and nonces_matched > 0:
        nonces_deleted = int(nonce_q.delete(synchronize_session=False) or 0)

    if not req.dry_run:
        db.commit()

    return {
        "dry_run": req.dry_run,
        "outbox": outbox_res,
        "completed_jobs": {"matched": jobs_matched, "deleted": jobs_deleted},
        "expired_nonces": {"matched": nonces_matched, "deleted": nonces_deleted},
    }


@router.get("/system/exceptions", response_model=Dict[str, Any])
def list_system_exceptions(
    status_filter: Optional[str] = Query(None, alias="status"),
    severity: Optional[str] = Query(None),
    exception_type: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    company_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return ExceptionService.list_paginated(
        db,
        current_user,
        status_filter=status_filter,
        severity=severity,
        exception_type=exception_type,
        branch_id=branch_id,
        company_id=company_id,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.post("/system/exceptions/sweep", response_model=Dict[str, Any])
def sweep_system_exceptions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    org_id = None if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    return ExceptionService.sweep_operational_exceptions(db, organization_id=org_id)


@router.post("/system/exceptions/{exception_id}/resolve", response_model=Dict[str, Any])
def resolve_system_exception(
    exception_id: int,
    req: ExceptionResolveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_branch_manager_or_higher),
):
    return ExceptionService.resolve(
        db,
        current_user,
        exception_id,
        resolution_notes=req.resolution_notes,
        status_value=req.status,
    )


@router.post("/webhooks/inbound/n8n", response_model=Dict[str, Any])
async def receive_signed_n8n_webhook(
    request: Request,
    x_logiflows_signature: Optional[str] = Header(None),
    x_logiflows_timestamp: Optional[str] = Header(None),
    x_logiflows_nonce: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Replay-protected signed inbound n8n automation webhook.
    Validates HMAC-SHA256, 300s timestamp window, single-use nonce, and never bypasses parcel state guards.
    """
    raw = await request.body()
    WebhookDispatcher.verify_signed_inbound_webhook(
        db,
        source="n8n",
        raw_body=raw,
        signature_header=x_logiflows_signature,
        timestamp_header=x_logiflows_timestamp,
        nonce_header=x_logiflows_nonce,
    )
    payload = json.loads(raw.decode("utf-8") or "{}")
    action = str(payload.get("action") or "").upper()
    if action == "TRIGGER_EXCEPTION_SWEEP":
        res = ExceptionService.sweep_operational_exceptions(db)
        return {"accepted": True, "action": action, "result": res}
    if action == "EMIT_OPERATIONAL_ALERT":
        env = {
            "event_id": f"n8n_{x_logiflows_nonce}",
            "event_type": "OPERATIONAL_EXCEPTION",
            "aggregate_type": "PARCEL",
            "aggregate_id": str(payload.get("parcel_id") or 0),
            "organization_id": payload.get("organization_id"),
            "branch_id": payload.get("branch_id"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload.get("payload") or {},
        }
        NotificationHub.enqueue_event_notifications(db, env)
        return {"accepted": True, "action": action}
    return {"accepted": True, "action": action or "ACK"}


@router.post("/system/worker/tick", response_model=Dict[str, Any])
def trigger_scheduled_worker_tick(
    max_jobs: int = Query(25, ge=1, le=200),
    x_worker_secret: Optional[str] = Header(None, alias="X-Worker-Secret"),
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """
    Protected provider-neutral worker tick entrypoint (Render external worker, Ubuntu cron,
    Oracle cron, Cloud Scheduler, or SUPER_ADMIN). Executes bounded outbox, FCM/email/webhook jobs, and escalations.
    """
    authorized = False
    configured_secret = (settings.WORKER_TRIGGER_SECRET or "").strip()
    if configured_secret and x_worker_secret and hmac.compare_digest(x_worker_secret, configured_secret):
        authorized = True

    if not authorized and authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1].strip()
        try:
            from app.core.security import decode_token

            payload = decode_token(token)
            if payload.get("type") == "access":
                uid = int(payload.get("sub") or 0)
                u = db.query(User).filter(User.id == uid, User.is_active == True).first()
                if u and u.role == UserRole.SUPER_ADMIN:
                    authorized = True
        except Exception:
            if settings.AUTH_PROVIDER in {"firebase", "hybrid"}:
                try:
                    from app.integrations.firebase_auth import (
                        resolve_user_for_firebase_identity,
                        verify_firebase_id_token,
                    )

                    ident = verify_firebase_id_token(token, check_revoked=True)
                    u = resolve_user_for_firebase_identity(db, ident)
                    if u.role == UserRole.SUPER_ADMIN and u.is_active:
                        authorized = True
                except Exception:
                    authorized = False

    if not authorized:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unauthorized worker trigger credentials.",
        )

    mode = (settings.BACKGROUND_WORKER_MODE or "in_process").strip().lower()
    if mode == "request_bounded":
        result = PlatformWorker.run_bounded_noncritical(db, max_jobs=min(max_jobs, 5))
    else:
        result = PlatformWorker.run_once(db, max_jobs=max_jobs)
    return {
        "executed": True,
        "mode": settings.BACKGROUND_WORKER_MODE,
        "worker_available": PlatformWorker.is_dispatch_worker_ready(db),
        "result": result,
    }
