"""FastAPI router exposing Phase 16 ML status, model governance, training runs, predictions, risk alerts & analytics."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import secrets
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.database.session import get_db
from app.dependencies.auth_deps import (
    require_branch_manager_or_higher as require_manager,
    require_org_admin,
    require_staff,
    resolve_scoped_org_id,
)
from app.ml.config import FEATURE_SCHEMA_VERSION
from app.ml.schemas import (
    BatchRecalculateRequest,
    MLStatusResponse,
    ModelActivationRequest,
    TrainingRunCreateRequest,
)
from app.models.branch import Branch
from app.models.enums import ParcelStatus, UserRole
from app.models.ml import (
    MLDatasetVersion,
    MLDelayRiskAlert,
    MLModelRegistry,
    MLMonitoringSnapshot,
    MLShipmentPrediction,
    MLTrainingRun,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.assignment_service import AssignmentService

router = APIRouter(prefix="/ml", tags=["Phase 16 ML & Predictive Logistics"])


def _parcel_org_id(parcel: Parcel) -> int:
    return int(
        parcel.current_owner_organization_id
        or parcel.booking_organization_id
        or (parcel.origin_branch.organization_id if parcel.origin_branch else None)
        or (parcel.dest_branch.organization_id if parcel.dest_branch else 1)
    )


def _get_scoped_parcel_for_staff(db: Session, current_user: User, tracking_number: str) -> Parcel:
    clean = tracking_number.strip().upper()
    parcel = db.query(Parcel).filter(Parcel.tracking_number == clean).first()
    if not parcel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
    org_id = _parcel_org_id(parcel)
    if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id != org_id:
        if not parcel.dest_branch or parcel.dest_branch.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found")
    return parcel


def _serialize_model(m: MLModelRegistry) -> Dict[str, Any]:
    return {
        "id": m.id,
        "model_name": m.model_name,
        "model_version": m.model_version,
        "task_type": m.task_type,
        "scope_organization_id": m.scope_organization_id,
        "algorithm": m.algorithm,
        "training_run_id": m.training_run_id,
        "dataset_version_id": m.dataset_version_id,
        "data_source": m.data_source,
        "is_synthetic": bool(m.is_synthetic),
        "training_record_count": m.training_record_count,
        "feature_schema_version": m.feature_schema_version,
        "evaluation_metrics": json.loads(m.evaluation_metrics_json) if m.evaluation_metrics_json else {},
        "baseline_comparison": json.loads(m.baseline_comparison_json) if m.baseline_comparison_json else {},
        "residual_quantiles": json.loads(m.residual_quantiles_json) if m.residual_quantiles_json else None,
        "global_importance": json.loads(m.global_importance_json) if m.global_importance_json else [],
        "artifact_checksum_sha256": m.artifact_checksum_sha256,
        "app_compatibility": m.app_compatibility,
        "status": m.status,
        "is_active": bool(m.is_active),
        "beats_baseline": bool(m.beats_baseline),
        "activation_timestamp": m.activation_timestamp.isoformat() if m.activation_timestamp else None,
        "deactivated_at": m.deactivated_at.isoformat() if m.deactivated_at else None,
        "deactivation_reason": m.deactivation_reason,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _serialize_run(r: MLTrainingRun) -> Dict[str, Any]:
    return {
        "id": r.id,
        "run_code": r.run_code,
        "organization_id": r.organization_id,
        "dataset_version_id": r.dataset_version_id,
        "task_type": r.task_type,
        "status": r.status,
        "data_source": r.data_source,
        "is_synthetic": bool(r.is_synthetic),
        "random_seed": r.random_seed,
        "train_count": r.train_count,
        "val_count": r.val_count,
        "test_count": r.test_count,
        "algorithms_compared": json.loads(r.algorithms_compared_json) if r.algorithms_compared_json else {},
        "comparison_summary": json.loads(r.comparison_summary_json) if r.comparison_summary_json else {},
        "selected_model_id": r.selected_model_id,
        "error_message": r.error_message,
        "duration_seconds": r.duration_seconds,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "completed_at": r.completed_at.isoformat() if r.completed_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/status", response_model=MLStatusResponse)
def get_ml_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Return active ML models, dataset inventory, MLOps snapshot & safety flags for operational roles."""
    from app.ml.data_extraction import get_dataset_inventory
    from app.ml.registry import get_active_model

    org_id = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    eta_m = get_active_model(db, task_type="END_TO_END_ETA", organization_id=org_id)
    delay_m = get_active_model(db, task_type="DELAY_CLASSIFICATION", organization_id=org_id)

    mon = (
        db.query(MLMonitoringSnapshot)
        .filter((MLMonitoringSnapshot.organization_id == org_id) | (MLMonitoringSnapshot.organization_id.is_(None)))
        .order_by(MLMonitoringSnapshot.created_at.desc())
        .first()
    )
    mon_dict = None
    if mon:
        mon_dict = {
            "id": mon.id,
            "prediction_count": mon.prediction_count,
            "fallback_count": mon.fallback_count,
            "avg_latency_ms": mon.avg_latency_ms,
            "p95_latency_ms": mon.p95_latency_ms,
            "mae_seconds": mon.mae_seconds,
            "drift_detected": bool(mon.drift_detected),
            "degradation_detected": bool(mon.degradation_detected),
            "created_at": mon.created_at.isoformat() if mon.created_at else None,
        }

    return MLStatusResponse(
        ml_enabled=bool(settings.ML_ENABLED),
        training_enabled=bool(settings.ML_TRAINING_ENABLED),
        synthetic_training_allowed=bool(settings.ml_synthetic_permitted),
        manual_workflow_mode=bool(settings.is_manual_mode),
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        active_models={
            "END_TO_END_ETA": _serialize_model(eta_m) if eta_m else None,
            "DELAY_CLASSIFICATION": _serialize_model(delay_m) if delay_m else None,
        },
        dataset_inventory=get_dataset_inventory(db, organization_id=org_id),
        recent_monitoring=mon_dict,
        risk_thresholds={
            "medium": float(settings.ML_RISK_MEDIUM_THRESHOLD),
            "high": float(settings.ML_RISK_HIGH_THRESHOLD),
            "critical": float(settings.ML_RISK_CRITICAL_THRESHOLD),
        },
    )


@router.get("/models", response_model=Dict[str, Any])
def list_ml_models(
    task_type: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """List governed ML models respecting tenant isolation."""
    q = db.query(MLModelRegistry)
    if current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(
            (MLModelRegistry.scope_organization_id == current_user.organization_id)
            | (MLModelRegistry.scope_organization_id.is_(None))
        )
    elif scoped_org_id is not None:
        q = q.filter(
            (MLModelRegistry.scope_organization_id == scoped_org_id)
            | (MLModelRegistry.scope_organization_id.is_(None))
        )
    if task_type:
        q = q.filter(MLModelRegistry.task_type == task_type.strip().upper())
    if status_filter:
        q = q.filter(MLModelRegistry.status == status_filter.strip().upper())

    total = q.count()
    items = (
        q.order_by(MLModelRegistry.is_active.desc(), MLModelRegistry.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "page": page, "page_size": page_size, "models": [_serialize_model(m) for m in items]}


@router.get("/models/{model_id}", response_model=Dict[str, Any])
def get_ml_model_detail(
    model_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    m = db.query(MLModelRegistry).filter(MLModelRegistry.id == model_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="ML model not found")
    if (
        current_user.role != UserRole.SUPER_ADMIN
        and m.scope_organization_id is not None
        and m.scope_organization_id != current_user.organization_id
    ):
        raise HTTPException(status_code=404, detail="ML model not found")
    return _serialize_model(m)


@router.post("/training-runs", response_model=Dict[str, Any], status_code=status.HTTP_202_ACCEPTED)
def start_training_run(
    payload: TrainingRunCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Trigger a governed ML training run via durable background jobs (or immediate admin execution)."""
    if not settings.ML_ENABLED or not settings.ML_TRAINING_ENABLED:
        raise HTTPException(status_code=409, detail="ML training is disabled by system configuration")

    target_org_id: Optional[int]
    if payload.allow_cross_company:
        if current_user.role != UserRole.SUPER_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-company ML training requires Super Admin authorization and data governance policy",
            )
        target_org_id = None
    else:
        target_org_id = (
            payload.organization_id
            if (current_user.role == UserRole.SUPER_ADMIN and payload.organization_id is not None)
            else (scoped_org_id or current_user.organization_id)
        )

    if payload.allow_synthetic_fallback and not settings.ml_synthetic_permitted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Synthetic training is prohibited in production mode",
        )

    run = MLTrainingRun(
        run_code=f"MLRUN-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}",
        organization_id=target_org_id,
        task_type=payload.task_type,
        status="QUEUED",
        data_source="PENDING",
        is_synthetic=bool(payload.allow_synthetic_fallback),
        random_seed=payload.random_seed,
        triggered_by_id=current_user.id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    job_payload = {
        "actor_id": current_user.id,
        "allow_synthetic_fallback": payload.allow_synthetic_fallback,
        "synthetic_shipment_count": payload.synthetic_shipment_count,
        "allow_cross_company": payload.allow_cross_company,
        "auto_activate_if_better": payload.auto_activate_if_better,
    }
    from app.ml.worker import MLWorker

    job = MLWorker.enqueue_training_job(db, training_run=run, payload=job_payload)

    if not payload.run_async:
        MLWorker.run_once(db, max_jobs=1)
        db.refresh(run)

    return {"job_id": job.id, "training_run": _serialize_run(run)}


@router.get("/training-runs", response_model=Dict[str, Any])
def list_training_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    q = db.query(MLTrainingRun)
    if current_user.role != UserRole.SUPER_ADMIN:
        q = q.filter(
            (MLTrainingRun.organization_id == current_user.organization_id)
            | (MLTrainingRun.organization_id.is_(None))
        )
    elif scoped_org_id is not None:
        q = q.filter(
            (MLTrainingRun.organization_id == scoped_org_id) | (MLTrainingRun.organization_id.is_(None))
        )
    total = q.count()
    items = (
        q.order_by(MLTrainingRun.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "page": page, "page_size": page_size, "training_runs": [_serialize_run(r) for r in items]}


@router.get("/training-runs/{run_id}", response_model=Dict[str, Any])
def get_training_run_detail(
    run_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    r = db.query(MLTrainingRun).filter(MLTrainingRun.id == run_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Training run not found")
    if (
        current_user.role != UserRole.SUPER_ADMIN
        and r.organization_id is not None
        and r.organization_id != current_user.organization_id
    ):
        raise HTTPException(status_code=404, detail="Training run not found")
    return _serialize_run(r)


@router.post("/models/{model_id}/activate", response_model=Dict[str, Any])
def activate_ml_model(
    model_id: int,
    payload: Optional[ModelActivationRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Promote an integrity-verified candidate model to ACTIVE."""
    from app.ml.registry import activate_model_version

    m = activate_model_version(
        db,
        actor=current_user,
        model_id=model_id,
        reason=payload.reason if payload else None,
        is_rollback=False,
    )
    return _serialize_model(m)


@router.post("/models/{model_id}/rollback", response_model=Dict[str, Any])
def rollback_ml_model(
    model_id: int,
    payload: Optional[ModelActivationRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
):
    """Roll back active inference safely to a prior compatible verified artifact."""
    from app.ml.registry import activate_model_version

    m = activate_model_version(
        db,
        actor=current_user,
        model_id=model_id,
        reason=(payload.reason if payload else None) or "Operator rollback triggered",
        is_rollback=True,
    )
    return _serialize_model(m)


@router.get("/shipments/{tracking_number}/prediction", response_model=Dict[str, Any])
def get_shipment_prediction(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Return latest intelligent ETA, delay probability, stage breakdown & explanation for a parcel."""
    from app.ml.inference import predict_for_parcel

    parcel = _get_scoped_parcel_for_staff(db, current_user, tracking_number)
    return predict_for_parcel(db, parcel, trigger_event="STAFF_VIEW", force_recalculate=False)


@router.post("/shipments/{tracking_number}/recalculate", response_model=Dict[str, Any])
def recalculate_shipment_prediction(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Force fresh point-in-time recalculation of ETA & delay risk bypassing cooldown."""
    from app.ml.inference import predict_for_parcel

    parcel = _get_scoped_parcel_for_staff(db, current_user, tracking_number)
    return predict_for_parcel(db, parcel, trigger_event="MANUAL_RECALCULATE", force_recalculate=True)


@router.get("/shipments/{tracking_number}/prediction-history", response_model=Dict[str, Any])
def get_shipment_prediction_history(
    tracking_number: str,
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_staff),
):
    """Fetch chronological prediction evolution + post-completion outcome error if delivered."""
    parcel = _get_scoped_parcel_for_staff(db, current_user, tracking_number)
    rows = (
        db.query(MLShipmentPrediction)
        .options(joinedload(MLShipmentPrediction.stages))
        .filter(MLShipmentPrediction.parcel_id == parcel.id)
        .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
        .limit(limit)
        .all()
    )
    from app.ml.inference import _serialize_prediction

    return {
        "tracking_number": parcel.tracking_number,
        "count": len(rows),
        "history": [_serialize_prediction(r, parcel.tracking_number) for r in rows],
    }


@router.get("/shipments/{tracking_number}/recommendations", response_model=Dict[str, Any])
def get_shipment_recommendations(
    tracking_number: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """
    Recommend eligible agents & compliant vehicles with transparent reasons while respecting
    manual-first assignment controls and capacity/maintenance/tenant constraints.
    """
    parcel = _get_scoped_parcel_for_staff(db, current_user, tracking_number)
    org_id = _parcel_org_id(parcel)
    elig = AssignmentService.list_eligible_agents(
        db,
        current_user,
        parcel_id=parcel.id,
        company_id=org_id,
        scoped_org_id=scoped_org_id,
    )
    from app.ml.recommendations import rank_eligible_agents_with_ml, recommend_vehicles_with_ml

    ranked_agents = rank_eligible_agents_with_ml(parcel, elig.get("agents", []))[:10]

    branch_id = parcel.current_branch_id or parcel.origin_branch_id
    vehicles = (
        db.query(Vehicle)
        .filter(Vehicle.organization_id == org_id, Vehicle.branch_id == branch_id, Vehicle.is_active == True)  # noqa: E712
        .limit(40)
        .all()
    )
    ranked_vehicles = recommend_vehicles_with_ml(db, parcel, vehicles)[:10]

    return {
        "tracking_number": parcel.tracking_number,
        "manual_approval_required": settings.is_manual_mode,
        "recommended_agents": ranked_agents,
        "recommended_vehicles": ranked_vehicles,
    }


@router.get("/delay-risks", response_model=Dict[str, Any])
def list_delay_risks(
    company_id: Optional[int] = Query(None),
    district: Optional[str] = Query(None),
    city: Optional[str] = Query(None),
    branch_id: Optional[int] = Query(None),
    stage: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    prediction_source: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Paginated, multi-filter tenant-scoped delay risk queue & predictions for active shipments."""
    eff_org = (
        company_id
        if current_user.role == UserRole.SUPER_ADMIN and company_id is not None
        else (scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id)
    )
    pq = (
        db.query(Parcel)
        .options(joinedload(Parcel.origin_branch), joinedload(Parcel.dest_branch))
        .filter(
            Parcel.delivery_status.notin_(
                [ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER]
            )
        )
    )
    if eff_org is not None:
        pq = pq.filter((Parcel.booking_organization_id == eff_org) | (Parcel.current_owner_organization_id == eff_org))
    eff_branch = branch_id or (
        current_user.branch_id if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id else None
    )
    if eff_branch is not None:
        pq = pq.filter(
            (Parcel.origin_branch_id == eff_branch)
            | (Parcel.dest_branch_id == eff_branch)
            | (Parcel.current_branch_id == eff_branch)
        )
    if district:
        dp = f"%{district.strip()}%"
        pq = pq.filter((Parcel.sender_district.ilike(dp)) | (Parcel.receiver_district.ilike(dp)))
    if city:
        cp = f"%{city.strip()}%"
        pq = pq.filter((Parcel.sender_city.ilike(cp)) | (Parcel.receiver_city.ilike(cp)))
    if date_from:
        pq = pq.filter(Parcel.created_at >= date_from)
    if date_to:
        pq = pq.filter(Parcel.created_at <= date_to)
    if search and search.strip():
        sp = f"%{search.strip()}%"
        pq = pq.filter(Parcel.tracking_number.ilike(sp))

    candidate_parcels = pq.order_by(Parcel.created_at.desc()).limit(100).all()
    pids = [p.id for p in candidate_parcels]

    # Batch load latest stored predictions cleanly (avoid N+1)
    latest_by_parcel: Dict[int, MLShipmentPrediction] = {}
    if pids:
        all_preds = (
            db.query(MLShipmentPrediction)
            .filter(MLShipmentPrediction.parcel_id.in_(pids))
            .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
            .all()
        )
        for pr in all_preds:
            if pr.parcel_id not in latest_by_parcel:
                latest_by_parcel[pr.parcel_id] = pr

    items: List[Dict[str, Any]] = []
    inline_synced = 0
    for p in candidate_parcels:
        pr = latest_by_parcel.get(p.id)
        if pr is None:
            if inline_synced >= max(10, page_size):
                # Avoid blocking request with hundreds of synchronous ML inferences; queue excess safely
                continue
            inline_synced += 1
            # Generate persisted baseline/ML prediction on demand for active parcels missing one
            from app.ml.inference import predict_for_parcel

            pred_dict = predict_for_parcel(db, p, trigger_event="RISK_DASHBOARD_SYNC", force_recalculate=False)
            p_stage = pred_dict["shipment_stage"]
            r_lvl = pred_dict["risk_level"]
            p_src = pred_dict["prediction_source"]
            d_prob = pred_dict["delay_probability"]
            eta_at = pred_dict["predicted_delivery_at"]
            dur_min = pred_dict["predicted_duration_minutes"]
            expl = pred_dict.get("explanation_factors", [])
            rec_action = pred_dict.get("recommended_action")
        else:
            p_stage = pr.shipment_stage
            r_lvl = pr.risk_level
            p_src = pr.prediction_source
            d_prob = round(float(pr.delay_probability), 4) if pr.delay_probability is not None else None
            eta_at = pr.predicted_delivery_at.isoformat() if pr.predicted_delivery_at else None
            dur_min = round(float(pr.predicted_duration_seconds) / 60.0, 1)
            e_data = json.loads(pr.explanation_json) if pr.explanation_json else {}
            expl = e_data.get("factors", [])
            rec_action = e_data.get("recommended_action")

        if stage and p_stage != stage.strip().upper():
            continue
        if risk_level and r_lvl != risk_level.strip().upper():
            continue
        if prediction_source and p_src != prediction_source.strip().upper():
            continue

        items.append(
            {
                "parcel_id": p.id,
                "tracking_number": p.tracking_number,
                "delivery_status": p.delivery_status.value,
                "shipment_stage": p_stage,
                "service_type": p.service_type.value if p.service_type else "STANDARD",
                "sender_city": p.sender_city,
                "receiver_city": p.receiver_city,
                "sender_district": p.sender_district,
                "receiver_district": p.receiver_district,
                "origin_branch_name": p.origin_branch.branch_name if p.origin_branch else None,
                "dest_branch_name": p.dest_branch.branch_name if p.dest_branch else None,
                "predicted_delivery_at": eta_at,
                "predicted_duration_minutes": dur_min,
                "delay_probability": d_prob,
                "risk_level": r_lvl,
                "prediction_source": p_src,
                "explanation_factors": expl[:3],
                "recommended_action": rec_action,
            }
        )

    risk_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "NO_SLA": 4}
    items.sort(key=lambda x: (risk_order.get(x["risk_level"], 5), -(x["delay_probability"] or 0.0)))
    total = len(items)
    sliced = items[(page - 1) * page_size : page * page_size]

    # Open persistent delay alerts for this scope
    aq = db.query(MLDelayRiskAlert).options(joinedload(MLDelayRiskAlert.parcel)).filter(MLDelayRiskAlert.status == "OPEN")
    if eff_org is not None:
        aq = aq.filter(MLDelayRiskAlert.organization_id == eff_org)
    if eff_branch is not None:
        aq = aq.filter((MLDelayRiskAlert.branch_id.is_(None)) | (MLDelayRiskAlert.branch_id == eff_branch))
    alerts = [
        {
            "id": a.id,
            "tracking_number": a.parcel.tracking_number if a.parcel else None,
            "risk_level": a.risk_level,
            "delay_probability": a.delay_probability,
            "predicted_delay_minutes": a.predicted_delay_minutes,
            "recommended_action": a.recommended_action,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in aq.order_by(MLDelayRiskAlert.created_at.desc()).limit(25).all()
    ]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "risk_items": sliced,
        "recent_alerts": alerts,
    }


@router.post("/delay-risks/{alert_id}/acknowledge", response_model=Dict[str, Any])
def acknowledge_delay_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
):
    alert = db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Delay alert not found")
    if current_user.role != UserRole.SUPER_ADMIN and alert.organization_id != current_user.organization_id:
        raise HTTPException(status_code=404, detail="Delay alert not found")
    alert.status = "ACKNOWLEDGED"
    alert.acknowledged_by_id = current_user.id
    alert.acknowledged_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": alert.id, "status": alert.status}


@router.get("/analytics", response_model=Dict[str, Any])
def get_ml_analytics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    """Aggregate real branch bottlenecks, risk distribution, ETA accuracy & prediction coverage."""
    eff_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id

    active_pq = db.query(Parcel).filter(
        Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER])
    )
    if eff_org is not None:
        active_pq = active_pq.filter(
            (Parcel.booking_organization_id == eff_org) | (Parcel.current_owner_organization_id == eff_org)
        )
    active_ids = [row[0] for row in active_pq.with_entities(Parcel.id).all()]

    pred_q = db.query(MLShipmentPrediction)
    if eff_org is not None:
        pred_q = pred_q.filter(MLShipmentPrediction.organization_id == eff_org)
    recent_preds = pred_q.order_by(MLShipmentPrediction.predicted_at.desc()).limit(500).all()

    latest_per_active: Dict[int, MLShipmentPrediction] = {}
    for pr in recent_preds:
        if pr.parcel_id not in latest_per_active:
            latest_per_active[pr.parcel_id] = pr

    covered_active = sum(1 for pid in active_ids if pid in latest_per_active)
    coverage_pct = round((covered_active / len(active_ids)) * 100.0, 1) if active_ids else 100.0

    risk_dist = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0, "NO_SLA": 0}
    for pr in latest_per_active.values():
        k = pr.risk_level if pr.risk_level in risk_dist else "LOW"
        risk_dist[k] += 1

    completed_errors = [float(pr.absolute_error_seconds) for pr in recent_preds if pr.absolute_error_seconds is not None]
    avg_eta_err_min = round((sum(completed_errors) / len(completed_errors)) / 60.0, 1) if completed_errors else None

    # Branch bottleneck aggregation using real pending + sorting queue counts
    bq = db.query(Branch).filter(Branch.is_active == True)  # noqa: E712
    if eff_org is not None:
        bq = bq.filter(Branch.organization_id == eff_org)
    branches = bq.limit(100).all()
    branch_map = {b.id: b for b in branches}

    pending_counts = dict(
        db.query(Parcel.origin_branch_id, func.count(Parcel.id))
        .filter(
            Parcel.delivery_status.in_(
                [ParcelStatus.BOOKED, ParcelStatus.PICKUP_SCHEDULED, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED]
            )
        )
        .group_by(Parcel.origin_branch_id)
        .all()
    )
    bottlenecks = []
    for bid, b in branch_map.items():
        cnt = int(pending_counts.get(bid, 0))
        if cnt > 0:
            bottlenecks.append(
                {
                    "branch_id": bid,
                    "branch_name": b.branch_name,
                    "city": b.city,
                    "pending_backlog_count": cnt,
                }
            )
    bottlenecks.sort(key=lambda x: -x["pending_backlog_count"])

    return {
        "organization_id": eff_org,
        "active_shipments_count": len(active_ids),
        "predicted_active_count": covered_active,
        "prediction_coverage_pct": coverage_pct,
        "high_risk_count": risk_dist["HIGH"],
        "critical_risk_count": risk_dist["CRITICAL"],
        "predicted_delayed_count": risk_dist["HIGH"] + risk_dist["CRITICAL"],
        "avg_eta_error_minutes": avg_eta_err_min,
        "risk_distribution": risk_dist,
        "branch_bottlenecks": bottlenecks[:10],
    }


@router.get("/monitoring", response_model=Dict[str, Any])
def get_ml_monitoring(
    window_hours: int = Query(168, ge=1, le=720),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_manager),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    from app.ml.monitoring import compute_and_record_monitoring_snapshot

    eff_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    live_snap = compute_and_record_monitoring_snapshot(db, organization_id=eff_org, window_hours=window_hours, persist=False)
    history = (
        db.query(MLMonitoringSnapshot)
        .filter((MLMonitoringSnapshot.organization_id == eff_org) | (MLMonitoringSnapshot.organization_id.is_(None)))
        .order_by(MLMonitoringSnapshot.created_at.desc())
        .limit(15)
        .all()
    )
    return {
        "current": live_snap,
        "snapshots": [
            {
                "id": s.id,
                "prediction_count": s.prediction_count,
                "fallback_count": s.fallback_count,
                "avg_latency_ms": s.avg_latency_ms,
                "p95_latency_ms": s.p95_latency_ms,
                "mae_seconds": s.mae_seconds,
                "interval_coverage_pct": s.interval_coverage_pct,
                "brier_score": s.brier_score,
                "drift_psi_max": s.drift_psi_max,
                "drift_detected": bool(s.drift_detected),
                "degradation_detected": bool(s.degradation_detected),
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in history
        ],
    }


@router.post("/monitoring/sweep", response_model=Dict[str, Any])
def trigger_monitoring_sweep(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    from app.ml.monitoring import compute_and_record_monitoring_snapshot

    eff_org = scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id
    return compute_and_record_monitoring_snapshot(db, organization_id=eff_org, persist=True)


@router.post("/predictions/batch-recalculate", response_model=Dict[str, Any])
def batch_recalculate_predictions(
    payload: BatchRecalculateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_org_admin),
    scoped_org_id: Optional[int] = Depends(resolve_scoped_org_id),
):
    eff_org = (
        payload.organization_id
        if current_user.role == UserRole.SUPER_ADMIN and payload.organization_id is not None
        else (scoped_org_id if current_user.role == UserRole.SUPER_ADMIN else current_user.organization_id)
    )
    pq = db.query(Parcel).filter(
        Parcel.delivery_status.notin_([ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER])
    )
    if eff_org is not None:
        pq = pq.filter((Parcel.booking_organization_id == eff_org) | (Parcel.current_owner_organization_id == eff_org))
    if payload.branch_id is not None:
        pq = pq.filter(
            (Parcel.origin_branch_id == payload.branch_id) | (Parcel.current_branch_id == payload.branch_id)
        )
    from app.ml.inference import predict_for_parcel

    parcels = pq.order_by(Parcel.created_at.desc()).limit(payload.limit).all()
    for p in parcels:
        predict_for_parcel(db, p, trigger_event="BATCH_RECALCULATE", force_recalculate=True, publish_events=False)
    return {"recalculated_count": len(parcels)}
