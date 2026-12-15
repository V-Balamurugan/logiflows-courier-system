"""GPFD weighted multi-criteria scoring, batched road ETA estimation, and deterministic tie-breaking."""
from __future__ import annotations

from datetime import datetime
import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.models.enums import VehicleType
from app.services.routing.base import VEHICLE_SPEED_KMH
from app.services.routing.local import estimate_road_distance_km
from app.services.routing.osrm import OSRMAdapter


def validate_and_normalize_weights(
    eta_weight: float,
    workload_weight: float,
    idle_weight: float,
    fairness_weight: float,
) -> Tuple[float, float, float, float]:
    """Validate weights are non-negative and normalize them to sum strictly to 1.0."""
    raw = [eta_weight, workload_weight, idle_weight, fairness_weight]
    if any(w < 0.0 for w in raw):
        raise ValueError("Scoring weights must be non-negative")
    total = sum(raw)
    if total <= 0.0:
        raise ValueError("Sum of GPFD scoring weights must be strictly positive")
    return (
        round(eta_weight / total, 6),
        round(workload_weight / total, 6),
        round(idle_weight / total, 6),
        round(fairness_weight / total, 6),
    )


def compute_road_etas_for_candidates(
    pickup_lat: float,
    pickup_lng: float,
    candidates: List[Dict[str, Any]],
    osrm_adapter: Optional[OSRMAdapter] = None,
) -> Tuple[Dict[int, Dict[str, Any]], str]:
    """
    Compute pickup travel distance (m) and duration (s) in one batched OSRM table call.
    Never confuses Haversine fallback with OSRM road travel; marks fallback explicitly as PROXIMITY_DEGRADED.
    """
    if not candidates:
        return {}, "NONE"

    results: Dict[int, Dict[str, Any]] = {}
    eta_source = "PROXIMITY_DEGRADED"
    adapter = osrm_adapter or OSRMAdapter()

    try:
        pts = [(pickup_lat, pickup_lng)] + [(c["latitude"], c["longitude"]) for c in candidates]
        matrix = adapter.compute_distance_duration_matrix(pts)
        if matrix is not None:
            dists_m, durs_s = matrix
            all_valid = True
            temp: Dict[int, Dict[str, Any]] = {}
            for idx, cand in enumerate(candidates):
                dist_val = dists_m[idx + 1][0]
                dur_val = durs_s[idx + 1][0]
                if dist_val is None or dur_val is None:
                    all_valid = False
                    break
                temp[cand["agent_user_id"]] = {
                    "road_distance_m": round(max(10.0, float(dist_val)), 1),
                    "pickup_eta_seconds": round(max(15.0, float(dur_val)), 1),
                    "eta_source": "OSRM_TABLE",
                    "is_degraded_estimate": False,
                }
            if all_valid and temp:
                return temp, "OSRM_TABLE"
    except Exception:
        pass

    # Explicit degraded fallback: never claim road geometry or traffic-aware ETA
    for cand in candidates:
        est_road_km = max(
            0.05,
            estimate_road_distance_km(cand["latitude"], cand["longitude"], pickup_lat, pickup_lng),
        )
        v_type = VehicleType(cand["vehicle_type"]) if cand.get("vehicle_type") in VehicleType._value2member_map_ else VehicleType.BIKE
        speed_kmh = max(12.0, VEHICLE_SPEED_KMH.get(v_type, 28.0))
        est_seconds = (est_road_km / speed_kmh) * 3600.0
        results[cand["agent_user_id"]] = {
            "road_distance_m": round(est_road_km * 1000.0, 1),
            "pickup_eta_seconds": round(max(30.0, est_seconds), 1),
            "eta_source": eta_source,
            "is_degraded_estimate": True,
        }
    return results, eta_source


def score_candidates_gpfd(
    candidates: Sequence[Dict[str, Any]],
    dispatch_request_id: int,
    policy_version: int = 1,
    eta_weight: float = 0.40,
    workload_weight: float = 0.30,
    idle_weight: float = 0.20,
    fairness_weight: float = 0.10,
    eta_cap_seconds: int = 1800,
    idle_cap_seconds: int = 3600,
    max_workload: int = 3,
    remaining_stops_map: Optional[Dict[int, int]] = None,
) -> List[Dict[str, Any]]:
    """
    Score eligible candidates using GPFD weighted criteria:
      Score = w_eta * ETA_SCORE + w_workload * WORKLOAD_SCORE + w_idle * IDLE_SCORE + w_fairness * FAIRNESS_SCORE

    All component scores range in [0, 100]. Tie-breaking follows §18 strictly:
      1. Fixed-precision final decision score (4 decimals) descending
      2. Eligible waiting duration descending
      3. Smoothed recent assignment rate ascending
      4. Earlier last confirmed assignment timestamp (None preferred first)
      5. Shorter pickup ETA ascending
      6. Deterministic SHA-256(dispatch_request_id:agent_user_id:policy_version) ascending
    """
    if not candidates:
        return []

    w_eta, w_work, w_idle, w_fair = validate_and_normalize_weights(
        eta_weight, workload_weight, idle_weight, fairness_weight
    )
    eta_cap = max(60.0, float(eta_cap_seconds))
    idle_cap = max(60.0, float(idle_cap_seconds))
    workload_cap = max(1.0, float(max_workload))
    stops_map = remaining_stops_map or {}

    # Compute smoothed assignment rates: (recent_confirmed + 0.5) / (max(avail_hours, 1.0) + 1.0)
    rates: Dict[int, float] = {}
    for c in candidates:
        uid = int(c["agent_user_id"])
        avail_h = max(0.0, float(c.get("recent_available_seconds", 0.0)) / 3600.0)
        confirmed = max(0, int(c.get("recent_confirmed_assignments", 0)))
        rates[uid] = round((confirmed + 0.5) / (avail_h + 1.0), 6)

    max_rate = max(rates.values()) if rates else 1.0
    min_rate = min(rates.values()) if rates else 0.0
    rate_span = max(0.05, max_rate - min_rate)

    scored: List[Dict[str, Any]] = []
    for c in candidates:
        uid = int(c["agent_user_id"])
        eta_sec = float(c.get("pickup_eta_seconds") or 600.0)
        is_degraded = bool(c.get("is_degraded_estimate", False))

        # §17: Do not treat degraded estimates identically to verified OSRM ETAs when competing directly
        effective_eta_for_score = eta_sec * 1.10 if is_degraded else eta_sec
        eta_score = round(100.0 * max(0.0, 1.0 - (effective_eta_for_score / eta_cap)), 4)

        active_assigns = float(c.get("active_assignments", 0))
        rem_stops = float(stops_map.get(uid, 0))
        veh_util = float(c.get("vehicle_utilization", 0.0))
        effective_workload = active_assigns + 0.35 * rem_stops + 0.25 * veh_util
        workload_score = round(100.0 * max(0.0, 1.0 - (effective_workload / workload_cap)), 4)

        idle_sec = max(0.0, float(c.get("idle_seconds", 0.0)))
        idle_score = round(100.0 * min(idle_sec / idle_cap, 1.0), 4)

        agent_rate = rates[uid]
        if max_rate == min_rate:
            fairness_score = round(100.0 / (1.0 + agent_rate), 4)
        else:
            fairness_score = round(100.0 * max(0.0, min(1.0, (max_rate - agent_rate) / rate_span)), 4)

        decision_score = round(
            w_eta * eta_score + w_work * workload_score + w_idle * idle_score + w_fair * fairness_score,
            4,
        )

        tie_digest = hashlib.sha256(f"{dispatch_request_id}:{uid}:{policy_version}".encode("utf-8")).hexdigest()[:16]
        last_conf: Optional[datetime] = c.get("last_confirmed_assignment_at")
        last_conf_ts = last_conf.timestamp() if last_conf else 0.0

        enriched = dict(c)
        enriched.update(
            {
                "eta_score": eta_score,
                "workload_score": workload_score,
                "idle_score": idle_score,
                "fairness_score": fairness_score,
                "fairness_snapshot_rate": agent_rate,
                "decision_score": decision_score,
                "tie_breaker_key": tie_digest,
                "_last_conf_sort": last_conf_ts,
            }
        )
        scored.append(enriched)

    scored.sort(
        key=lambda x: (
            -x["decision_score"],
            -float(x.get("idle_seconds", 0.0)),
            float(x["fairness_snapshot_rate"]),
            float(x["_last_conf_sort"]),
            float(x.get("pickup_eta_seconds") or 999999.0),
            x["tie_breaker_key"],
        )
    )
    for idx, item in enumerate(scored, start=1):
        item["rank"] = idx
        item.pop("_last_conf_sort", None)
    return scored


def build_decision_summary(winner: Dict[str, Any], ranked: Sequence[Dict[str, Any]], eta_source: str) -> str:
    """Create human-readable explainable selection summary without exposing protected attributes or PII."""
    parts = [
        f"Agent #{winner['agent_user_id']} ({winner.get('agent_name', 'Agent')}) selected with GPFD score {winner['decision_score']:.2f}/100",
        f"ETA {round(float(winner.get('pickup_eta_seconds') or 0) / 60.0, 1)} min ({eta_source})",
        f"{int(winner.get('active_assignments', 0))} active tasks",
        f"{int(float(winner.get('idle_seconds', 0)) // 60)} min idle",
    ]
    if len(ranked) > 1:
        runner_up = ranked[1]
        if abs(winner["decision_score"] - runner_up["decision_score"]) < 1e-4:
            parts.append("won deterministic fairness/idle tie-breaker")
    return "; ".join(parts) + "."


def evaluate_route_insertion_detour(
    existing_stops: Sequence[Tuple[float, float]],
    candidate_lat: float,
    candidate_lng: float,
    agent_lat: Optional[float] = None,
    agent_lng: Optional[float] = None,
    vehicle_type: VehicleType = VehicleType.BIKE,
    max_detour_km: float = 4.5,
) -> Dict[str, Any]:
    """
    Level-1 greedy stop insertion heuristic: evaluate inserting a new stop into an active route
    and compute minimal incremental detour distance (km) and marginal ETA (seconds).
    """
    pts = list(existing_stops)
    if agent_lat is not None and agent_lng is not None:
        pts = [(float(agent_lat), float(agent_lng))] + pts

    speed_kmh = max(12.0, VEHICLE_SPEED_KMH.get(vehicle_type, 28.0))
    if len(pts) == 0:
        return {
            "insert_index": 0,
            "marginal_detour_km": 0.0,
            "marginal_eta_seconds": 60.0,
            "feasible": True,
        }
    if len(pts) == 1:
        km = estimate_road_distance_km(pts[0][0], pts[0][1], candidate_lat, candidate_lng)
        return {
            "insert_index": 1,
            "marginal_detour_km": round(km, 2),
            "marginal_eta_seconds": round((km / speed_kmh) * 3600.0, 1),
            "feasible": km <= max(max_detour_km, 10.0),
        }

    best_idx = len(pts)
    best_detour = estimate_road_distance_km(pts[-1][0], pts[-1][1], candidate_lat, candidate_lng)
    for i in range(len(pts) - 1):
        a_lat, a_lng = pts[i]
        b_lat, b_lng = pts[i + 1]
        direct = estimate_road_distance_km(a_lat, a_lng, b_lat, b_lng)
        via = estimate_road_distance_km(a_lat, a_lng, candidate_lat, candidate_lng) + estimate_road_distance_km(
            candidate_lat, candidate_lng, b_lat, b_lng
        )
        detour = max(0.0, via - direct)
        if detour < best_detour:
            best_detour = detour
            best_idx = i + 1

    return {
        "insert_index": best_idx,
        "marginal_detour_km": round(best_detour, 2),
        "marginal_eta_seconds": round((best_detour / speed_kmh) * 3600.0, 1),
        "feasible": best_detour <= max_detour_km,
    }
