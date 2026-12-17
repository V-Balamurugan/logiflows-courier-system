"""Explainable AI helpers generating non-fabricated operational reason codes for managers and customers."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.core.config import settings

CAUSATION_DISCLAIMER = (
    "Factors reflect observed statistical associations and operational queue telemetry at prediction time; "
    "predicted timestamps are estimates rather than guaranteed delivery commitments."
)


def build_operational_explanations(
    features: Dict[str, Any],
    *,
    shipment_stage: str,
    delay_probability: Optional[float],
    risk_level: str,
    predicted_duration_seconds: float,
    model_importance: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Produce truthful, feature-grounded explanation factors for operations staff and a sanitized
    plain-language message for customers (hiding internal branch backlogs & agent workload telemetry).
    """
    factors: List[Dict[str, Any]] = []

    rem_km = float(features.get("remaining_distance_km") or 0.0)
    if rem_km > 0:
        factors.append(
            {
                "factor": "remaining_distance_km",
                "label": "Remaining Road Distance",
                "impact_direction": "INCREASES_DURATION" if rem_km > 150.0 else "NORMAL",
                "magnitude": round(rem_km, 1),
                "detail": f"{rem_km:.1f} km estimated remaining road distance to destination",
            }
        )

    sorting_backlog = int(features.get("branch_sorting_backlog") or 0)
    branch_pending = int(features.get("branch_pending_count") or 0)
    if sorting_backlog >= 4 or branch_pending >= 10:
        factors.append(
            {
                "factor": "branch_sorting_backlog",
                "label": "Origin / Transit Branch Queue",
                "impact_direction": "INCREASES_RISK",
                "magnitude": float(sorting_backlog + branch_pending),
                "detail": f"{branch_pending} pending parcel(s) and {sorting_backlog} awaiting sorting at active branch",
            }
        )

    veh_util = float(features.get("vehicle_utilization_pct") or 0.0)
    if veh_util >= 80.0 or int(features.get("vehicle_in_maintenance") or 0) == 1:
        factors.append(
            {
                "factor": "vehicle_utilization_pct",
                "label": "Vehicle Capacity / Maintenance Status",
                "impact_direction": "INCREASES_RISK",
                "magnitude": round(veh_util, 1),
                "detail": (
                    "Assigned vehicle flagged in maintenance"
                    if int(features.get("vehicle_in_maintenance") or 0) == 1
                    else f"Vehicle payload utilization at {veh_util:.0f}%"
                ),
            }
        )

    pending_stops = int(features.get("agent_pending_stops") or 0)
    if pending_stops >= 4:
        factors.append(
            {
                "factor": "agent_pending_stops",
                "label": "Remaining Route Stops",
                "impact_direction": "INCREASES_DURATION",
                "magnitude": float(pending_stops),
                "detail": f"Active run currently carries {pending_stops} remaining stops",
            }
        )

    manifest_wait = float(features.get("manifest_waiting_minutes") or 0.0)
    if manifest_wait >= 30.0:
        factors.append(
            {
                "factor": "manifest_waiting_minutes",
                "label": "Linehaul Dispatch Wait Time",
                "impact_direction": "INCREASES_DURATION",
                "magnitude": round(manifest_wait, 1),
                "detail": f"Parcel waiting {manifest_wait:.0f} min for linehaul manifest departure",
            }
        )

    hist_delay = float(features.get("branch_historical_delay_rate") or 0.0)
    if hist_delay >= 0.20:
        factors.append(
            {
                "factor": "branch_historical_delay_rate",
                "label": "Historical Corridor Delay Rate",
                "impact_direction": "INCREASES_RISK",
                "magnitude": round(hist_delay * 100.0, 1),
                "detail": f"Observed historical branch delay rate {hist_delay * 100.0:.1f}% prior to prediction time",
            }
        )

    coord_conf = float(features.get("coordinate_confidence") or 1.0)
    if coord_conf < 0.70 or float(features.get("agent_gps_age_seconds") or 0.0) > 120.0:
        factors.append(
            {
                "factor": "coordinate_confidence",
                "label": "Location / GPS Signal Freshness",
                "impact_direction": "INCREASES_UNCERTAINTY",
                "magnitude": round(coord_conf, 2),
                "detail": f"Coordinate confidence {coord_conf:.2f}; wider ETA uncertainty band applied",
            }
        )

    if not factors:
        factors.append(
            {
                "factor": "baseline_corridor_flow",
                "label": "Normal Operating Corridor Conditions",
                "impact_direction": "STABLE",
                "magnitude": round(predicted_duration_seconds / 3600.0, 2),
                "detail": "Road distance, branch queue, and vehicle capacity within normal parameters",
            }
        )

    # Action recommendation preserving manual approval workflow
    action: Optional[str] = None
    if risk_level in {"HIGH", "CRITICAL"}:
        if shipment_stage == "PICKUP_ETA":
            action = "Review pickup assignment queue and dispatch an eligible nearby courier manually."
        elif shipment_stage == "BRANCH_PROCESSING":
            action = "Prioritize sorting scan and allocate a compliant linehaul vehicle manifest."
        elif shipment_stage == "LINEHAUL_ETA":
            action = "Monitor inter-branch arrival schedule and prepare destination branch receiving team."
        elif shipment_stage == "LAST_MILE_ETA":
            action = "Review active stop sequence or assign backup last-mile capacity at destination branch."

    # Strictly customer-safe message (zero internal queue numbers, zero employee performance data)
    stage_phrases = {
        "PICKUP_ETA": "scheduled for courier pickup",
        "ORIGIN_BRANCH_ETA": "on the way to the origin courier facility",
        "BRANCH_PROCESSING": "being sorted and prepared for intercity dispatch at our hub",
        "LINEHAUL_ETA": "travelling to the destination city branch",
        "LAST_MILE_ETA": "with the local delivery team for final handover",
        "COMPLETED": "delivered",
    }
    stage_desc = stage_phrases.get(shipment_stage, "in progress")
    if shipment_stage == "COMPLETED":
        cust_msg = "Your parcel has been delivered."
    elif risk_level in {"HIGH", "CRITICAL"} and delay_probability is not None and delay_probability >= settings.ML_RISK_HIGH_THRESHOLD:
        cust_msg = f"Your parcel is {stage_desc}. Traffic or transit conditions may extend delivery; the estimated delivery window has been updated."
    else:
        cust_msg = f"Your parcel is {stage_desc}. Tracking and delivery window estimates are up to date."

    return {
        "factors": factors[:6],
        "recommended_action": action,
        "customer_message": cust_msg,
        "global_feature_importance": (model_importance or [])[:6],
        "disclaimer": CAUSATION_DISCLAIMER,
    }
