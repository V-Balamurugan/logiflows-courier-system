"""MLOps production monitoring, accuracy tracking, calibration, PSI drift & degradation detection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any, Dict, List, Optional
import numpy as np
from sqlalchemy.orm import Session

from app.core.config import settings
from app.ml.registry import get_active_model
from app.models.ml import MLDelayRiskAlert, MLModelRegistry, MLMonitoringSnapshot, MLShipmentPrediction


def compute_psi(expected_probs: np.ndarray, actual_probs: np.ndarray, bins: int = 5) -> float:
    """Compute Population Stability Index (PSI) across bounded probability/residual bins."""
    if len(expected_probs) < 10 or len(actual_probs) < 10:
        return 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    exp_hist, _ = np.histogram(np.clip(expected_probs, 0.0, 1.0), bins=edges)
    act_hist, _ = np.histogram(np.clip(actual_probs, 0.0, 1.0), bins=edges)
    exp_pct = np.maximum(0.001, exp_hist / max(1, len(expected_probs)))
    act_pct = np.maximum(0.001, act_hist / max(1, len(actual_probs)))
    psi = float(np.sum((act_pct - exp_pct) * np.log(act_pct / exp_pct)))
    return round(max(0.0, psi), 4)


def compute_and_record_monitoring_snapshot(
    db: Session,
    *,
    organization_id: Optional[int] = None,
    window_hours: int = 24 * 7,
    persist: bool = True,
) -> Dict[str, Any]:
    """Aggregate live inference health, actual error metrics, calibration & drift warnings."""
    now = datetime.now(timezone.utc)
    win_start = now - timedelta(hours=window_hours)

    pq = db.query(MLShipmentPrediction).filter(MLShipmentPrediction.predicted_at >= win_start)
    if organization_id is not None:
        pq = pq.filter(MLShipmentPrediction.organization_id == organization_id)
    preds = pq.order_by(MLShipmentPrediction.predicted_at.asc()).all()

    active_eta = get_active_model(db, task_type="END_TO_END_ETA", organization_id=organization_id)
    active_delay = get_active_model(db, task_type="DELAY_CLASSIFICATION", organization_id=organization_id)

    pred_count = len(preds)
    fallback_cnt = sum(1 for p in preds if p.is_fallback)
    latencies = [float(p.inference_latency_ms or 0.0) for p in preds]
    avg_lat = round(float(np.mean(latencies)), 2) if latencies else 0.0
    p95_lat = round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0
    miss_rate = round(float(np.mean([float(p.feature_missing_rate or 0.0) for p in preds])), 4) if preds else 0.0

    completed = [p for p in preds if p.outcome_recorded_at is not None and p.absolute_error_seconds is not None]
    mae_sec: Optional[float] = None
    rmse_sec: Optional[float] = None
    coverage_pct: Optional[float] = None
    brier_val: Optional[float] = None

    if completed:
        abs_errs = np.asarray([float(p.absolute_error_seconds) for p in completed], dtype=float)
        sq_errs = np.asarray(
            [
                (float(p.actual_duration_seconds or 0.0) - float(p.predicted_duration_seconds or 0.0)) ** 2
                for p in completed
            ],
            dtype=float,
        )
        mae_sec = round(float(np.mean(abs_errs)), 2)
        rmse_sec = round(float(np.sqrt(np.mean(sq_errs))), 2)
        cov_items = [bool(p.within_interval_actual) for p in completed if p.within_interval_actual is not None]
        if cov_items:
            coverage_pct = round(float(np.mean(cov_items)) * 100.0, 2)

        sla_completed = [p for p in completed if p.was_delayed_actual is not None and p.delay_probability is not None]
        if sla_completed:
            brier_val = round(
                float(
                    np.mean(
                        [
                            (float(p.delay_probability) - (1.0 if p.was_delayed_actual else 0.0)) ** 2
                            for p in sla_completed
                        ]
                    )
                ),
                4,
            )

    # Compare early window vs recent half delay probabilities for distribution drift (PSI)
    probs = [float(p.delay_probability) for p in preds if p.delay_probability is not None]
    psi_val = None
    drift_detected = False
    if len(probs) >= int(settings.ML_MONITORING_MIN_SAMPLES or 20):
        half = len(probs) // 2
        psi_val = compute_psi(np.asarray(probs[:half]), np.asarray(probs[half:]))
        drift_detected = bool(psi_val >= float(settings.ML_DRIFT_PSI_THRESHOLD or 0.25))

    degradation_detected = bool(
        mae_sec is not None
        and len(completed) >= int(settings.ML_MONITORING_MIN_SAMPLES or 20)
        and mae_sec > float(settings.ML_MAX_MAE_DEGRADATION_SECONDS or 7200.0)
    )

    alert_q = db.query(MLDelayRiskAlert).filter(MLDelayRiskAlert.status == "OPEN")
    if organization_id is not None:
        alert_q = alert_q.filter(MLDelayRiskAlert.organization_id == organization_id)
    open_alerts = alert_q.count()

    summary = {
        "organization_id": organization_id,
        "window_start": win_start.isoformat(),
        "window_end": now.isoformat(),
        "prediction_count": pred_count,
        "failure_count": 0,
        "fallback_count": fallback_cnt,
        "fallback_rate_pct": round((fallback_cnt / pred_count) * 100.0, 1) if pred_count else 0.0,
        "avg_latency_ms": avg_lat,
        "p95_latency_ms": p95_lat,
        "feature_missing_rate": miss_rate,
        "completed_outcomes_count": len(completed),
        "mae_seconds": mae_sec,
        "mae_minutes": round(mae_sec / 60.0, 2) if mae_sec is not None else None,
        "rmse_seconds": rmse_sec,
        "interval_coverage_pct": coverage_pct,
        "brier_score": brier_val,
        "drift_psi_max": psi_val,
        "drift_detected": drift_detected,
        "degradation_detected": degradation_detected,
        "open_delay_alerts": open_alerts,
        "active_eta_model": (
            {"id": active_eta.id, "version": active_eta.model_version, "algorithm": active_eta.algorithm}
            if active_eta
            else None
        ),
        "active_delay_model": (
            {"id": active_delay.id, "version": active_delay.model_version, "algorithm": active_delay.algorithm}
            if active_delay
            else None
        ),
    }

    if persist:
        snap = MLMonitoringSnapshot(
            organization_id=organization_id,
            model_id=active_eta.id if active_eta else None,
            window_start=win_start,
            window_end=now,
            prediction_count=pred_count,
            failure_count=0,
            fallback_count=fallback_cnt,
            avg_latency_ms=avg_lat,
            p95_latency_ms=p95_lat,
            feature_missing_rate=miss_rate,
            mae_seconds=mae_sec,
            rmse_seconds=rmse_sec,
            interval_coverage_pct=coverage_pct,
            brier_score=brier_val,
            drift_psi_max=psi_val,
            drift_detected=drift_detected,
            degradation_detected=degradation_detected,
            details_json=json.dumps(summary),
        )
        db.add(snap)
        db.commit()
        summary["snapshot_id"] = snap.id

    return summary
