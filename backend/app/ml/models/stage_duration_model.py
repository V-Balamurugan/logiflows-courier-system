"""Stage-wise duration allocation & decomposition reconciling total ETA across remaining courier stages."""
from __future__ import annotations

from typing import Any, Dict, List

from app.ml.baseline import estimate_stage_breakdown_baseline


def scale_stage_durations_to_total(
    features: Dict[str, Any],
    *,
    current_stage: str,
    is_interdistrict: bool,
    predicted_total_seconds: float,
    model_version: str,
    prediction_source: str,
) -> List[Dict[str, Any]]:
    """
    Anchor stage breakdown proportions to deterministic physical constraints while aligning total
    remaining duration cleanly with the active ETA regressor when available.
    Excludes completed stages and skips linehaul/origin hub stages on local direct hops.
    """
    base_stages = estimate_stage_breakdown_baseline(
        features,
        current_stage=current_stage,
        is_interdistrict=is_interdistrict,
    )
    if current_stage == "COMPLETED":
        return base_stages

    active_sum = sum(
        float(s["predicted_duration_seconds"])
        for s in base_stages
        if not s["is_completed"] and not s["is_skipped"]
    )
    target_total = max(60.0, float(predicted_total_seconds))
    factor = (target_total / active_sum) if active_sum > 0 else 1.0

    scaled: List[Dict[str, Any]] = []
    for st in base_stages:
        if st["is_completed"] or st["is_skipped"]:
            scaled.append(st)
            continue
        sec = round(max(60.0, float(st["predicted_duration_seconds"]) * factor), 1)
        scaled.append(
            {
                **st,
                "predicted_duration_seconds": sec,
                "model_version": model_version,
                "prediction_source": prediction_source,
            }
        )
    return scaled
