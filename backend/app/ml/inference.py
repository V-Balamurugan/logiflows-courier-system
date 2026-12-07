"""Real-time single & batch ETA/delay prediction engine with cooldowns, fallback, alerts & SSE broadcast."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import time
from typing import Any, Dict, List, Optional
import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.baseline import predict_baseline
from app.ml.config import FEATURE_SCHEMA_VERSION, classify_risk_level
from app.ml.explainability import build_operational_explanations
from app.ml.feature_engineering import build_live_parcel_features
from app.ml.models.delay_model import predict_delay_probability
from app.ml.models.eta_model import predict_positive_eta
from app.ml.models.stage_duration_model import scale_stage_durations_to_total
from app.ml.registry import get_active_model, load_verified_artifact
from app.models.enums import ParcelStatus, UserRole
from app.models.ml import (
    MLDelayRiskAlert,
    MLModelRegistry,
    MLMonitoringSnapshot,
    MLShipmentPrediction,
    MLStagePrediction,
)
from app.models.parcel import Parcel
from app.models.user import User
from app.services.broadcaster import milestone_broadcaster, route_event_broadcaster
from app.services.notification_service import NotificationService

logger = logging.getLogger(__name__)

TERMINAL_OR_EXCEPTION_STATUSES = {
    ParcelStatus.CANCELLED,
    ParcelStatus.RETURN_TO_ORIGIN,
    ParcelStatus.RETURN_IN_TRANSIT,
    ParcelStatus.RETURNED_TO_SENDER,
    ParcelStatus.DELIVERED,
}


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_prediction(pred: MLShipmentPrediction, tracking_number: str) -> Dict[str, Any]:
    expl = json.loads(pred.explanation_json) if pred.explanation_json else {}
    return {
        "id": pred.id,
        "tracking_number": tracking_number,
        "parcel_id": pred.parcel_id,
        "organization_id": pred.organization_id,
        "shipment_stage": pred.shipment_stage,
        "predicted_duration_seconds": round(float(pred.predicted_duration_seconds), 1),
        "predicted_duration_minutes": round(float(pred.predicted_duration_seconds) / 60.0, 1),
        "predicted_delivery_at": pred.predicted_delivery_at.isoformat() if pred.predicted_delivery_at else None,
        "uncertainty_low_at": pred.uncertainty_low_at.isoformat() if pred.uncertainty_low_at else None,
        "uncertainty_high_at": pred.uncertainty_high_at.isoformat() if pred.uncertainty_high_at else None,
        "uncertainty_method": pred.uncertainty_method,
        "confidence_level": pred.confidence_level,
        "delay_probability": round(float(pred.delay_probability), 4) if pred.delay_probability is not None else None,
        "risk_level": pred.risk_level,
        "has_promised_deadline": bool(pred.has_promised_deadline),
        "model_version": pred.model_version,
        "prediction_source": pred.prediction_source,
        "is_fallback": bool(pred.is_fallback),
        "fallback_reason": pred.fallback_reason,
        "trigger_event": pred.trigger_event,
        "customer_message": pred.customer_message or "",
        "explanation_factors": expl.get("factors", []),
        "recommended_action": expl.get("recommended_action"),
        "global_feature_importance": expl.get("global_feature_importance", []),
        "disclaimer": expl.get("disclaimer", ""),
        "inference_latency_ms": round(float(pred.inference_latency_ms), 2),
        "predicted_at": pred.predicted_at.isoformat() if pred.predicted_at else None,
        "actual_delivery_at": pred.actual_delivery_at.isoformat() if pred.actual_delivery_at else None,
        "actual_duration_seconds": pred.actual_duration_seconds,
        "absolute_error_seconds": pred.absolute_error_seconds,
        "was_delayed_actual": pred.was_delayed_actual,
        "stages": [
            {
                "stage_name": st.stage_name,
                "stage_order": st.stage_order,
                "is_completed": bool(st.is_completed),
                "is_skipped": bool(st.is_skipped),
                "predicted_duration_seconds": round(float(st.predicted_duration_seconds), 1),
                "predicted_duration_minutes": round(float(st.predicted_duration_seconds) / 60.0, 1),
                "model_version": st.model_version,
                "prediction_source": st.prediction_source,
                "notes": st.notes,
            }
            for st in (pred.stages or [])
        ],
    }


def _trigger_delay_alerts_and_notifications(
    db: Session,
    parcel: Parcel,
    pred: MLShipmentPrediction,
    *,
    previous_pred: Optional[MLShipmentPrediction],
    explanation: Dict[str, Any],
    now: datetime,
) -> Optional[MLDelayRiskAlert]:
    """Create deduplicated delay risk alerts & send manager + meaningful customer ETA notifications."""
    if pred.risk_level not in {"HIGH", "CRITICAL"}:
        return None
    if parcel.delivery_status in TERMINAL_OR_EXCEPTION_STATUSES:
        return None

    dedup = f"mlrisk:{parcel.id}:{pred.risk_level}:{now.strftime('%Y%m%d%H')}"
    existing = db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.dedup_key == dedup).first()
    if existing:
        return existing

    delay_min = None
    promised_dt = _to_utc(parcel.delivery_window_end or parcel.expected_delivery_date)
    if promised_dt and pred.predicted_delivery_at:
        delay_min = round(max(0.0, (_to_utc(pred.predicted_delivery_at) - promised_dt).total_seconds() / 60.0), 1)

    rec_action = explanation.get("recommended_action") or "Review shipment queue and coordinate mitigation."
    alert = MLDelayRiskAlert(
        parcel_id=parcel.id,
        organization_id=pred.organization_id,
        branch_id=pred.branch_id,
        shipment_prediction_id=pred.id,
        risk_level=pred.risk_level,
        delay_probability=float(pred.delay_probability or 0.0),
        predicted_delay_minutes=delay_min,
        dedup_key=dedup,
        status="OPEN",
        recommended_action=rec_action,
        reasons_json=json.dumps(explanation.get("factors", [])),
    )
    db.add(alert)
    db.flush()

    managers = (
        db.query(User)
        .filter(
            User.organization_id == pred.organization_id,
            User.is_active == True,  # noqa: E712
            User.role.in_([UserRole.BRANCH_MANAGER, UserRole.ORG_ADMIN]),
        )
        .all()
    )
    for mgr in managers:
        if mgr.role == UserRole.BRANCH_MANAGER and mgr.branch_id and pred.branch_id and mgr.branch_id != pred.branch_id:
            continue
        NotificationService.send_in_app_to_user(
            db,
            mgr,
            organization_id=pred.organization_id,
            branch_id=pred.branch_id,
            parcel_id=parcel.id,
            category="DELAY_RISK",
            severity="CRITICAL" if pred.risk_level == "CRITICAL" else "HIGH",
            title=f"{pred.risk_level} Delay Risk: {parcel.tracking_number}",
            message_body=(
                f"Predicted delay probability {round(float(pred.delay_probability or 0.0) * 100)}%. "
                f"Action: {rec_action}"
            ),
            template_id="ML_DELAY_RISK_ALERT",
            action_url="/ai-intelligence",
            dedup_key=f"mlrisk:{alert.id}:mgr:{mgr.id}",
        )
    alert.notification_sent = True

    # Customer notification ONLY on meaningful ETA shift (>= threshold) with zero internal operational leaks
    if parcel.customer_id:
        customer_user = db.query(User).filter(User.id == parcel.customer_id, User.is_active == True).first()  # noqa: E712
        eta_shift_min = 999.0
        if previous_pred and previous_pred.predicted_delivery_at and pred.predicted_delivery_at:
            eta_shift_min = abs(
                (_to_utc(pred.predicted_delivery_at) - _to_utc(previous_pred.predicted_delivery_at)).total_seconds()
            ) / 60.0
        if customer_user and eta_shift_min >= float(settings.ML_SIGNIFICANT_ETA_CHANGE_MINUTES or 20.0):
            NotificationService.send_in_app_to_user(
                db,
                customer_user,
                organization_id=pred.organization_id,
                parcel_id=parcel.id,
                category="CUSTOMER_ETA_UPDATE",
                severity="INFO",
                title=f"Delivery Window Update: {parcel.tracking_number}",
                message_body=pred.customer_message or "Your estimated delivery window has been updated.",
                template_id="ML_CUSTOMER_ETA_UPDATE",
                action_url=f"/tracking?number={parcel.tracking_number}",
                dedup_key=f"custa:{parcel.id}:{now.strftime('%Y%m%d%H')}",
            )
            alert.customer_eta_notified = True

    return alert


def predict_for_parcel(
    db: Session,
    parcel: Parcel,
    *,
    trigger_event: str = "MANUAL_QUERY",
    force_recalculate: bool = False,
    as_of_utc: Optional[datetime] = None,
    override_road_distance_km: Optional[float] = None,
    override_road_duration_min: Optional[float] = None,
    persist: bool = True,
    publish_events: bool = True,
) -> Dict[str, Any]:
    """
    Generate or retrieve cooldown-deduplicated intelligent ETA + delay prediction for a parcel.
    Automatically falls back to the deterministic baseline if ML is disabled, degraded, or unverified.
    """
    t0 = time.perf_counter()
    now = _to_utc(as_of_utc) or datetime.now(timezone.utc)
    ctx = build_live_parcel_features(
        db,
        parcel,
        as_of_utc=now,
        override_road_distance_km=override_road_distance_km,
        override_road_duration_min=override_road_duration_min,
    )
    features = ctx["features"]
    meta = ctx["meta"]

    latest_pred = (
        db.query(MLShipmentPrediction)
        .filter(MLShipmentPrediction.parcel_id == parcel.id)
        .order_by(MLShipmentPrediction.predicted_at.desc(), MLShipmentPrediction.id.desc())
        .first()
    )

    if (
        not force_recalculate
        and latest_pred is not None
        and latest_pred.feature_snapshot_hash == meta["feature_hash"]
        and latest_pred.predicted_at
        and (now - _to_utc(latest_pred.predicted_at)).total_seconds() < float(settings.ML_PREDICTION_COOLDOWN_SECONDS or 300)
    ):
        return _serialize_prediction(latest_pred, parcel.tracking_number)

    # Separate handling for terminal / returned / cancelled states
    if parcel.delivery_status in {ParcelStatus.CANCELLED, ParcelStatus.RETURN_TO_ORIGIN, ParcelStatus.RETURN_IN_TRANSIT, ParcelStatus.RETURNED_TO_SENDER}:
        fallback_reason = f"Shipment in non-standard terminal/return state ({parcel.delivery_status.value})"
        base_out = predict_baseline(features, meta=meta, fallback_reason=fallback_reason)
        base_out["predicted_duration_seconds"] = 0.0
        base_out["predicted_delivery_at"] = None
        base_out["uncertainty_low_at"] = None
        base_out["uncertainty_high_at"] = None
        base_out["delay_probability"] = None
        base_out["risk_level"] = "LOW"
        eta_model_reg: Optional[MLModelRegistry] = None
        delay_model_reg: Optional[MLModelRegistry] = None
        global_imp: List[Dict[str, Any]] = []
    elif not settings.ML_ENABLED or not settings.INTELLIGENT_ETA_ENABLED or meta["current_shipment_stage"] == "COMPLETED":
        reason = "ML disabled or shipment completed"
        base_out = predict_baseline(features, meta=meta, fallback_reason=reason)
        eta_model_reg = None
        delay_model_reg = None
        global_imp = []
    else:
        org_id = meta["organization_id"]
        # Check monitoring degradation guard
        degraded_snap = (
            db.query(MLMonitoringSnapshot)
            .filter(
                (MLMonitoringSnapshot.organization_id == org_id) | (MLMonitoringSnapshot.organization_id.is_(None)),
                MLMonitoringSnapshot.degradation_detected == True,  # noqa: E712
            )
            .order_by(MLMonitoringSnapshot.created_at.desc())
            .first()
        )
        eta_model_reg = get_active_model(db, task_type="END_TO_END_ETA", organization_id=org_id)
        delay_model_reg = get_active_model(db, task_type="DELAY_CLASSIFICATION", organization_id=org_id)

        if degraded_snap and eta_model_reg and degraded_snap.model_id == eta_model_reg.id:
            base_out = predict_baseline(
                features,
                meta=meta,
                fallback_reason="Active ML model flagged for performance degradation; using deterministic baseline",
            )
            eta_model_reg = None
            delay_model_reg = None
            global_imp = []
        elif eta_model_reg is None:
            base_out = predict_baseline(
                features,
                meta=meta,
                fallback_reason="No active promoted ETA ML model; using deterministic stage-aware baseline",
            )
            global_imp = []
        else:
            try:
                eta_bundle = load_verified_artifact(eta_model_reg)
                if eta_bundle.get("feature_schema_version") != FEATURE_SCHEMA_VERSION:
                    raise ValueError("Incompatible feature schema version in loaded artifact")
                X_live = pd.DataFrame([features])
                pred_sec = float(predict_positive_eta(eta_bundle["pipeline"], X_live)[0])

                quant = eta_bundle.get("residual_quantiles") or (
                    json.loads(eta_model_reg.residual_quantiles_json) if eta_model_reg.residual_quantiles_json else None
                )
                pred_dt = now + timedelta(seconds=pred_sec)
                if quant:
                    low_sec = max(60.0, pred_sec + float(quant["lower_residual_offset_sec"]))
                    high_sec = max(low_sec + 60.0, pred_sec + float(quant["upper_residual_offset_sec"]))
                    unc_method = "EMPIRICAL_RESIDUAL_INTERVAL"
                    conf_level = float(quant.get("confidence", 0.80))
                else:
                    margin = max(900.0, pred_sec * 0.16)
                    low_sec = max(60.0, pred_sec - margin)
                    high_sec = pred_sec + margin
                    unc_method = "HEURISTIC_RANGE"
                    conf_level = 0.80

                delay_prob: Optional[float] = None
                if meta["has_promised_deadline"]:
                    if delay_model_reg is not None:
                        try:
                            d_bundle = load_verified_artifact(delay_model_reg)
                            delay_prob = round(float(predict_delay_probability(d_bundle["pipeline"], X_live)[0]), 4)
                        except Exception as derr:
                            logger.warning("Delay classifier fallback to baseline heuristic: %s", derr)
                            delay_prob = predict_baseline(features, meta=meta)["delay_probability"]
                    else:
                        delay_prob = predict_baseline(features, meta=meta)["delay_probability"]

                stages = scale_stage_durations_to_total(
                    features,
                    current_stage=meta["current_shipment_stage"],
                    is_interdistrict=bool(meta["is_interdistrict"]),
                    predicted_total_seconds=pred_sec,
                    model_version=eta_model_reg.model_version,
                    prediction_source="ML_MODEL",
                )
                global_imp = eta_bundle.get("global_importance") or []
                base_out = {
                    "predicted_duration_seconds": round(pred_sec, 1),
                    "predicted_delivery_at": pred_dt,
                    "uncertainty_low_at": now + timedelta(seconds=low_sec),
                    "uncertainty_high_at": now + timedelta(seconds=high_sec),
                    "uncertainty_method": unc_method,
                    "confidence_level": conf_level,
                    "delay_probability": delay_prob,
                    "risk_level": classify_risk_level(delay_prob, meta["has_promised_deadline"]),
                    "model_version": eta_model_reg.model_version,
                    "prediction_source": "ML_MODEL",
                    "is_fallback": False,
                    "fallback_reason": None,
                    "stages": stages,
                }
            except Exception as exc:
                logger.warning("ML inference failed for %s (%s); serving deterministic baseline.", parcel.tracking_number, exc)
                base_out = predict_baseline(
                    features,
                    meta=meta,
                    fallback_reason=f"ML inference error fallback ({type(exc).__name__})",
                )
                eta_model_reg = None
                delay_model_reg = None
                global_imp = []

    expl = build_operational_explanations(
        features,
        shipment_stage=meta["current_shipment_stage"],
        delay_probability=base_out["delay_probability"],
        risk_level=base_out["risk_level"],
        predicted_duration_seconds=base_out["predicted_duration_seconds"],
        model_importance=global_imp,
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    rec = MLShipmentPrediction(
        parcel_id=parcel.id,
        organization_id=meta["organization_id"],
        branch_id=meta["branch_id"],
        prediction_type="END_TO_END_ETA",
        shipment_stage=meta["current_shipment_stage"],
        predicted_duration_seconds=float(base_out["predicted_duration_seconds"]),
        predicted_delivery_at=base_out["predicted_delivery_at"],
        uncertainty_low_at=base_out["uncertainty_low_at"],
        uncertainty_high_at=base_out["uncertainty_high_at"],
        uncertainty_method=base_out["uncertainty_method"],
        confidence_level=float(base_out["confidence_level"]),
        delay_probability=base_out["delay_probability"],
        risk_level=base_out["risk_level"],
        has_promised_deadline=bool(meta["has_promised_deadline"]),
        eta_model_id=eta_model_reg.id if eta_model_reg else None,
        delay_model_id=delay_model_reg.id if delay_model_reg else None,
        model_version=base_out["model_version"],
        prediction_source=base_out["prediction_source"],
        is_fallback=bool(base_out["is_fallback"]),
        fallback_reason=base_out["fallback_reason"],
        trigger_event=trigger_event,
        feature_snapshot_hash=meta["feature_hash"],
        feature_missing_rate=float(meta["feature_missing_rate"]),
        explanation_json=json.dumps(expl),
        customer_message=expl["customer_message"],
        inference_latency_ms=latency_ms,
        predicted_at=now,
    )

    if persist:
        db.add(rec)
        db.flush()
        for st in base_out["stages"]:
            db.add(
                MLStagePrediction(
                    shipment_prediction_id=rec.id,
                    parcel_id=parcel.id,
                    stage_name=st["stage_name"],
                    stage_order=int(st["stage_order"]),
                    is_completed=bool(st["is_completed"]),
                    is_skipped=bool(st["is_skipped"]),
                    predicted_duration_seconds=float(st["predicted_duration_seconds"]),
                    model_version=st["model_version"],
                    prediction_source=st["prediction_source"],
                    notes=st.get("notes"),
                )
            )
        _trigger_delay_alerts_and_notifications(
            db, parcel, rec, previous_pred=latest_pred, explanation=expl, now=now
        )
        db.commit()
        db.refresh(rec)

        if publish_events:
            try:
                eta_iso = rec.predicted_delivery_at.isoformat() if rec.predicted_delivery_at else None
                route_event_broadcaster.broadcast(
                    f"parcel:{parcel.tracking_number}",
                    "ETA_CHANGED",
                    {
                        "tracking_number": parcel.tracking_number,
                        "predicted_delivery_at": eta_iso,
                        "risk_level": rec.risk_level,
                        "prediction_source": rec.prediction_source,
                        "customer_message": rec.customer_message,
                    },
                    organization_id=rec.organization_id,
                )
                milestone_broadcaster.broadcast(
                    parcel.tracking_number,
                    {
                        "event": "eta_updated",
                        "tracking_number": parcel.tracking_number,
                        "predicted_delivery_at": eta_iso,
                        "predicted_delivery_window_start": rec.uncertainty_low_at.isoformat() if rec.uncertainty_low_at else None,
                        "predicted_delivery_window_end": rec.uncertainty_high_at.isoformat() if rec.uncertainty_high_at else None,
                        "prediction_source": rec.prediction_source,
                        "customer_message": rec.customer_message,
                    },
                )
            except Exception:
                pass

    return _serialize_prediction(rec, parcel.tracking_number)


def record_actual_outcome_for_parcel(db: Session, parcel: Parcel) -> int:
    """
    Backfill actual outcome metrics on prior predictions once a shipment completes (`DELIVERED`)
    without retroactively mutating original predicted values.
    """
    if parcel.delivery_status != ParcelStatus.DELIVERED:
        return 0
    delivered_at = _to_utc(parcel.actual_delivery_date or datetime.now(timezone.utc))
    promised_at = _to_utc(parcel.delivery_window_end or parcel.expected_delivery_date)
    was_delayed = bool(promised_at and delivered_at > promised_at) if promised_at else None

    preds = (
        db.query(MLShipmentPrediction)
        .filter(
            MLShipmentPrediction.parcel_id == parcel.id,
            MLShipmentPrediction.outcome_recorded_at.is_(None),
        )
        .all()
    )
    updated = 0
    for pr in preds:
        pred_at = _to_utc(pr.predicted_at) or delivered_at
        actual_rem = max(0.0, (delivered_at - pred_at).total_seconds())
        pr.actual_delivery_at = delivered_at
        pr.actual_duration_seconds = round(actual_rem, 1)
        pr.absolute_error_seconds = round(abs(actual_rem - float(pr.predicted_duration_seconds)), 1)
        pr.was_delayed_actual = was_delayed
        if pr.uncertainty_low_at and pr.uncertainty_high_at:
            pr.within_interval_actual = bool(
                _to_utc(pr.uncertainty_low_at) <= delivered_at <= _to_utc(pr.uncertainty_high_at)
            )
        pr.outcome_recorded_at = delivered_at
        updated += 1

    # Auto-resolve any still-OPEN delay risk alerts when shipment finishes
    for al in (
        db.query(MLDelayRiskAlert)
        .filter(MLDelayRiskAlert.parcel_id == parcel.id, MLDelayRiskAlert.status.in_(["OPEN", "ACKNOWLEDGED"]))
        .all()
    ):
        al.status = "RESOLVED"
        al.resolved_at = delivered_at

    if updated:
        db.commit()
    return updated
