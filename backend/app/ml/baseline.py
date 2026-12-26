"""Stage-aware deterministic baseline ETA & heuristic risk fallback engine."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from typing import Any, Dict, List, Optional

from app.ml.config import STAGE_ORDER, classify_risk_level

BASELINE_VERSION = "DETERMINISTIC_BASELINE_V1"


def _num(features: Dict[str, Any], key: str, default: float) -> float:
    val = features.get(key)
    try:
        f = float(val) if val is not None else default
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def estimate_stage_breakdown_baseline(
    features: Dict[str, Any],
    *,
    current_stage: str,
    is_interdistrict: bool,
) -> List[Dict[str, Any]]:
    """Compute stage-by-stage deterministic remaining duration estimates (seconds)."""
    stage_idx = STAGE_ORDER.index(current_stage) if current_stage in STAGE_ORDER else 0
    if current_stage == "COMPLETED":
        stage_idx = len(STAGE_ORDER)

    pickup_km = max(0.3, _num(features, "agent_distance_to_pickup_km", 3.0))
    active_tasks = max(0.0, _num(features, "agent_active_assignments", 1.0))
    pickup_sec = max(600.0, ((pickup_km / 26.0) * 3600.0) + active_tasks * 720.0 + 600.0)

    origin_inward_sec = max(600.0, 1200.0 if _num(features, "branch_pending_count", 2.0) < 10 else 1800.0)

    proc_min = max(20.0, _num(features, "branch_historical_processing_minutes", 75.0))
    manifest_wait_min = max(0.0, _num(features, "manifest_waiting_minutes", 45.0 if is_interdistrict else 0.0))
    branch_proc_sec = max(900.0, (proc_min + manifest_wait_min * 0.5) * 60.0)

    rem_km = max(1.0, _num(features, "remaining_distance_km", _num(features, "road_distance_km", 25.0)))
    base_road_min = _num(features, "baseline_road_duration_minutes", (rem_km / 38.0) * 60.0)
    linehaul_sec = max(1800.0, base_road_min * 60.0 * 0.72) if is_interdistrict else 0.0

    svc_min = max(6.0, _num(features, "agent_historical_service_minutes", 12.0))
    pending_stops = max(0.0, _num(features, "agent_pending_stops", 2.0))
    last_mile_road_sec = max(600.0, (min(rem_km, 25.0) / 24.0) * 3600.0)
    last_mile_sec = last_mile_road_sec + (pending_stops * 300.0) + (svc_min * 60.0)

    raw_durations = {
        "PICKUP_ETA": pickup_sec,
        "ORIGIN_BRANCH_ETA": origin_inward_sec,
        "BRANCH_PROCESSING": branch_proc_sec if is_interdistrict else 0.0,
        "LINEHAUL_ETA": linehaul_sec if is_interdistrict else 0.0,
        "LAST_MILE_ETA": last_mile_sec,
    }

    stages: List[Dict[str, Any]] = []
    for idx, st_name in enumerate(STAGE_ORDER):
        is_completed = idx < stage_idx
        is_skipped = (not is_interdistrict) and st_name in {"BRANCH_PROCESSING", "LINEHAUL_ETA"}
        dur_sec = 0.0 if (is_completed or is_skipped) else round(max(60.0, raw_durations[st_name]), 1)
        stages.append(
            {
                "stage_name": st_name,
                "stage_order": idx + 1,
                "is_completed": is_completed,
                "is_skipped": is_skipped,
                "predicted_duration_seconds": dur_sec,
                "model_version": BASELINE_VERSION,
                "prediction_source": "DETERMINISTIC_BASELINE",
                "notes": (
                    "Stage already completed"
                    if is_completed
                    else ("Skipped for local intra-branch delivery" if is_skipped else None)
                ),
            }
        )
    return stages


def predict_baseline(
    features: Dict[str, Any],
    *,
    meta: Dict[str, Any],
    fallback_reason: Optional[str] = None,
) -> Dict[str, Any]:
    """Produce complete deterministic baseline ETA, stage decomposition, heuristic range & SLA risk."""
    now = datetime.fromisoformat(str(meta["prediction_timestamp"]))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    stage = str(meta.get("current_shipment_stage") or features.get("current_shipment_stage") or "PICKUP_ETA")
    is_inter = bool(meta.get("is_interdistrict", int(_num(features, "is_interdistrict", 0)) == 1))
    has_deadline = bool(meta.get("has_promised_deadline", False))

    if stage == "COMPLETED":
        stages = estimate_stage_breakdown_baseline(features, current_stage="COMPLETED", is_interdistrict=is_inter)
        return {
            "predicted_duration_seconds": 0.0,
            "predicted_delivery_at": now,
            "uncertainty_low_at": now,
            "uncertainty_high_at": now,
            "uncertainty_method": "HEURISTIC_RANGE",
            "confidence_level": 0.80,
            "delay_probability": 0.0 if has_deadline else None,
            "risk_level": "LOW" if has_deadline else "NO_SLA",
            "model_version": BASELINE_VERSION,
            "prediction_source": "DETERMINISTIC_BASELINE",
            "is_fallback": True,
            "fallback_reason": fallback_reason or "Shipment already completed",
            "stages": stages,
        }

    stages = estimate_stage_breakdown_baseline(features, current_stage=stage, is_interdistrict=is_inter)
    total_sec = round(max(300.0, sum(s["predicted_duration_seconds"] for s in stages)), 1)
    pred_dt = now + timedelta(seconds=total_sec)

    # Heuristic +-18% or +-20 min band clearly labeled HEURISTIC_RANGE
    margin_sec = max(1200.0, total_sec * 0.18)
    low_dt = now + timedelta(seconds=max(60.0, total_sec - margin_sec))
    high_dt = now + timedelta(seconds=total_sec + margin_sec)

    delay_prob: Optional[float] = None
    if has_deadline:
        sla_rem_sec = _num(features, "sla_remaining_hours", 24.0) * 3600.0
        backlog_factor = min(0.25, _num(features, "branch_sorting_backlog", 0.0) * 0.015)
        hist_rate = _num(features, "branch_historical_delay_rate", 0.10)
        z = ((total_sec - sla_rem_sec) / max(3600.0, total_sec * 0.28)) + backlog_factor + (hist_rate - 0.10)
        delay_prob = round(float(1.0 / (1.0 + math.exp(-max(-10.0, min(10.0, z))))), 4)

    risk_level = classify_risk_level(delay_prob, has_deadline)
    return {
        "predicted_duration_seconds": total_sec,
        "predicted_delivery_at": pred_dt,
        "uncertainty_low_at": low_dt,
        "uncertainty_high_at": high_dt,
        "uncertainty_method": "HEURISTIC_RANGE",
        "confidence_level": 0.80,
        "delay_probability": delay_prob,
        "risk_level": risk_level,
        "model_version": BASELINE_VERSION,
        "prediction_source": "DETERMINISTIC_BASELINE",
        "is_fallback": True,
        "fallback_reason": fallback_reason or "Deterministic road & operational median baseline",
        "stages": stages,
    }
