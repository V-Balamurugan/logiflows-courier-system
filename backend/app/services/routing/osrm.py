"""OSRM Trip and Route adapter with CircuitBreaker, road polyline geometry, and diagnostic checks."""
import logging
import time
from typing import Callable, List, Optional, Sequence, Tuple

import httpx

from app.core.config import settings
from app.models.enums import VehicleType
from app.schemas.route_plan import (
    AlternativeRouteResult,
    DistanceBasis,
    OptimizationStatus,
    PerStopETAResult,
    RouteLegResult,
    RoutePlanResult,
    RouteProvenance,
    RouteStep,
)
from app.services.routing.base import (
    STOP_SERVICE_MINUTES,
    BaseRoutingProvider,
    CircuitBreaker,
    Waypoint,
)
from app.services.routing.local import LocalHaversineOptimizer
from app.services.routing.ors import _request_with_retry

logger = logging.getLogger(__name__)


def _format_maneuver_instruction(step: dict) -> RouteStep:
    """Convert an OSRM step object into a clean turn-by-turn navigation instruction."""
    maneuver = step.get("maneuver") or {}
    m_type = str(maneuver.get("type") or "continue").lower()
    modifier = maneuver.get("modifier")
    road_name = str(step.get("name") or step.get("ref") or "").strip()
    road_suffix = f" onto {road_name}" if road_name else ""

    if m_type == "depart":
        text = f"Depart{road_suffix}"
    elif m_type == "arrive":
        text = f"Arrive at destination{f' ({road_name})' if road_name else ''}"
    elif m_type in {"roundabout", "rotary"}:
        exit_num = maneuver.get("exit")
        exit_str = f" take exit {exit_num}" if exit_num else ""
        text = f"Enter roundabout and{exit_str}{road_suffix}".strip()
    elif m_type == "turn" and modifier:
        text = f"Turn {modifier}{road_suffix}"
    elif m_type == "fork" and modifier:
        text = f"Keep {modifier} at fork{road_suffix}"
    elif modifier and "uturn" in str(modifier).lower():
        text = f"Make a U-turn{road_suffix}"
    elif modifier:
        text = f"{m_type.title()} {modifier}{road_suffix}"
    else:
        text = f"Continue{road_suffix}"

    raw_loc = maneuver.get("location")
    loc = [round(float(raw_loc[1]), 6), round(float(raw_loc[0]), 6)] if isinstance(raw_loc, list) and len(raw_loc) >= 2 else None
    return RouteStep(
        instruction=text,
        maneuver_type=m_type,
        maneuver_modifier=str(modifier) if modifier else None,
        road_name=road_name,
        distance_m=max(0.0, float(step.get("distance", 0.0))),
        duration_s=max(0.0, float(step.get("duration", 0.0))),
        location=loc,
    )


def _extract_steps_and_roads(route_obj: dict) -> Tuple[List[RouteStep], List[str]]:
    steps: List[RouteStep] = []
    roads: List[str] = []
    seen_roads = set()
    for leg in route_obj.get("legs") or []:
        for raw_step in leg.get("steps") or []:
            parsed = _format_maneuver_instruction(raw_step)
            steps.append(parsed)
            if parsed.road_name and parsed.road_name not in seen_roads:
                seen_roads.add(parsed.road_name)
                roads.append(parsed.road_name)
    return steps, roads


class OSRMAdapter(BaseRoutingProvider):
    """
    OSRM Trip / Route adapter using OpenStreetMap road topology.

    Limitations:
    - Standard public OSRM demo server (router.project-osrm.org) is strictly for development/demonstration.
    - Commercial vehicle restrictions (axle load, height, hazardous cargo) are NOT enforced by standard car profile.
    - Endpoints must be configured to self-hosted OSRM instances for production deployments.
    """

    name = "osrm"
    provider_name = "osrm"

    def __init__(
        self,
        base_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        max_retries: Optional[int] = None,
        transport: Optional[httpx.BaseTransport] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        circuit_breaker: Optional[CircuitBreaker] = None,
    ):
        self.base_url = (base_url or settings.OSRM_BASE_URL).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.ROUTING_TIMEOUT_SECONDS
        self.max_retries = max_retries if max_retries is not None else settings.ROUTING_MAX_RETRIES
        self.transport = transport
        self.sleep_fn = sleep_fn
        self.circuit_breaker = circuit_breaker or CircuitBreaker(
            name="osrm",
            failure_threshold=3,
            recovery_timeout_seconds=30.0,
        )

    def check_health(self) -> bool:
        """Check availability of configured OSRM server."""
        try:
            with httpx.Client(timeout=2.0, transport=self.transport) as client:
                resp = client.get(f"{self.base_url}/health")
                return resp.status_code == 200
        except Exception:
            return False

    def compute_route(
        self,
        start: Tuple[float, float],
        waypoints: Sequence[Waypoint],
        vehicle_type: VehicleType = VehicleType.VAN,
        objective: str = "FASTEST",
        return_to_hub: bool = True,
    ) -> RoutePlanResult:
        if not self.circuit_breaker.can_execute():
            raise RuntimeError(
                f"Circuit breaker for {self.name} is OPEN (failure threshold exceeded). Rejecting call."
            )

        baseline_plan = LocalHaversineOptimizer.compute_route(
            start=start,
            waypoints=waypoints,
            vehicle_type=vehicle_type,
            objective="MANUAL",
            return_to_hub=return_to_hub,
        )
        if not waypoints:
            return baseline_plan

        coords = [f"{start[1]},{start[0]}"] + [f"{wp.longitude},{wp.latitude}" for wp in waypoints]
        normalized_obj = (objective or "FASTEST").strip().upper()
        alternatives_list: List[AlternativeRouteResult] = []
        algo_note: Optional[str] = None

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                if normalized_obj in {"MANUAL", "SHORTEST", "SHORTEST_DISTANCE"} or len(waypoints) == 1:
                    if return_to_hub and normalized_obj == "MANUAL":
                        coords.append(f"{start[1]},{start[0]}")
                    coord_str = ";".join(coords)
                    url = f"{self.base_url}/route/v1/driving/{coord_str}"
                    params = {
                        "overview": "full",
                        "geometries": "geojson",
                        "steps": "true",
                        "alternatives": "true",
                    }
                    resp = _request_with_retry(
                        client,
                        "GET",
                        url,
                        max_retries=self.max_retries,
                        sleep_fn=self.sleep_fn,
                        params=params,
                    )
                    data = resp.json()
                    routes = data.get("routes") or []
                    if not routes:
                        raise ValueError("OSRM route returned empty routes")

                    for r_idx, cand in enumerate(routes):
                        cand_raw = cand.get("geometry", {}).get("coordinates") or []
                        cand_geom = [
                            [round(float(pt[1]), 6), round(float(pt[0]), 6)]
                            for pt in cand_raw
                            if len(pt) >= 2
                        ]
                        cand_steps, cand_roads = _extract_steps_and_roads(cand)
                        alternatives_list.append(
                            AlternativeRouteResult(
                                route_index=r_idx,
                                distance_m=float(cand.get("distance", 0.0)),
                                duration_s=float(cand.get("duration", 0.0)),
                                geometry=cand_geom,
                                road_names=cand_roads[:6],
                                steps=cand_steps,
                                label=(
                                    f"Route {r_idx + 1}: via {cand_roads[0]}"
                                    if cand_roads
                                    else f"Route Option {r_idx + 1}"
                                ),
                            )
                        )

                    if normalized_obj in {"SHORTEST", "SHORTEST_DISTANCE"} and len(routes) > 1:
                        selected_idx = min(
                            range(len(routes)),
                            key=lambda i: float(routes[i].get("distance", float("inf"))),
                        )
                        route_obj = routes[selected_idx]
                        algo_note = (
                            "Selected shortest road-distance route among OSRM alternatives; "
                            "standard OSRM car profile uses travel-time hierarchy."
                        )
                    else:
                        selected_idx = min(
                            range(len(routes)),
                            key=lambda i: float(routes[i].get("duration", float("inf"))),
                        )
                        route_obj = routes[selected_idx] if normalized_obj != "MANUAL" else routes[0]
                        algo_note = "Selected fastest road route via OSRM /route/v1/driving."
                    ordered_indices = list(range(len(waypoints)))
                else:
                    coord_str = ";".join(coords)
                    url = f"{self.base_url}/trip/v1/driving/{coord_str}"
                    params = {
                        "source": "first",
                        "roundtrip": "true" if return_to_hub else "false",
                        "overview": "full",
                        "geometries": "geojson",
                        "steps": "true",
                    }
                    if not return_to_hub:
                        params["destination"] = "any"
                    resp = _request_with_retry(
                        client,
                        "GET",
                        url,
                        max_retries=self.max_retries,
                        sleep_fn=self.sleep_fn,
                        params=params,
                    )
                    data = resp.json()
                    trips = data.get("trips") or []
                    osrm_waypoints = data.get("waypoints") or []
                    if not trips or len(osrm_waypoints) != len(waypoints) + 1:
                        raise ValueError("OSRM trip response missing trips or waypoints")
                    route_obj = trips[0]
                    indexed_order = [
                        (int(osrm_waypoints[i + 1]["waypoint_index"]), i) for i in range(len(waypoints))
                    ]
                    indexed_order.sort(key=lambda pair: pair[0])
                    ordered_indices = [pair[1] for pair in indexed_order]
                    algo_note = "Multi-stop sequence solved via OSRM /trip/v1/driving heuristic."

            self.circuit_breaker.record_success()
        except Exception as exc:
            self.circuit_breaker.record_failure(exc)
            raise

        raw_geom = route_obj.get("geometry", {}).get("coordinates") or []
        road_geometry: List[List[float]] = [
            [round(float(pt[1]), 6), round(float(pt[0]), 6)] for pt in raw_geom if len(pt) >= 2
        ]
        parsed_steps, _ = _extract_steps_and_roads(route_obj)
        legs_data = route_obj.get("legs") or []
        expected_legs = len(ordered_indices) + (1 if return_to_hub else 0)
        if len(legs_data) != expected_legs:
            raise ValueError(f"OSRM returned {len(legs_data)} legs, expected {expected_legs}")

        legs: List[RouteLegResult] = []
        per_stop_eta: List[PerStopETAResult] = []
        cum_duration_s = 0.0

        prev_idx = -1
        for i, leg in enumerate(legs_data):
            dist_m = float(leg.get("distance", 0.0))
            drive_s = float(leg.get("duration", 0.0))
            service_s = STOP_SERVICE_MINUTES * 60.0 if i < len(ordered_indices) else 0.0
            leg_duration_s = round(drive_s + service_s, 1)

            target_idx = ordered_indices[i] if i < len(ordered_indices) else -1
            legs.append(
                RouteLegResult(
                    from_index=prev_idx,
                    to_index=target_idx,
                    distance_m=dist_m,
                    duration_s=leg_duration_s,
                    distance_basis=DistanceBasis.PROVIDER_ROAD,
                )
            )

            cum_duration_s += leg_duration_s
            if i < len(ordered_indices):
                per_stop_eta.append(
                    PerStopETAResult(
                        stop_index=target_idx,
                        eta_minutes_from_start=round(cum_duration_s / 60.0, 1),
                        distance_from_prev_m=dist_m,
                        duration_from_prev_s=leg_duration_s,
                        service_time_s=service_s,
                    )
                )
            prev_idx = target_idx

        total_distance_m = sum(leg.distance_m for leg in legs)
        total_duration_s = cum_duration_s

        warnings: List[str] = [
            "OSRM routing utilized; commercial HGV restrictions not actively enforced on standard profiles."
        ]

        return RoutePlanResult(
            provider_used=self.name,
            fallback_used=False,
            fallback_reason=None,
            ordered_stops=ordered_indices,
            legs=legs,
            total_distance_m=total_distance_m,
            total_duration_s=total_duration_s,
            geometry=road_geometry,
            per_stop_eta=per_stop_eta,
            objective=objective,
            optimization_status=OptimizationStatus.FEASIBLE,
            warnings=warnings,
            provenance=RouteProvenance(
                data_source="OSRM_TRIP_ROUTE",
                algorithm="OSRM-v5",
                version="v5",
            ),
            baseline_distance_m=baseline_plan.baseline_distance_m,
            steps=parsed_steps,
            alternatives=alternatives_list,
            algorithm_notes=algo_note,
        )

    def compute_distance_duration_matrix(
        self, points: Sequence[Tuple[float, float]]
    ) -> Optional[Tuple[List[List[float]], List[List[float]]]]:
        """Query OSRM /table/v1/driving with bounded TTL caching and single-flight request deduplication."""
        if len(points) < 2 or len(points) > 25 or not self.circuit_breaker.can_execute():
            return None
        coord_str = ";".join(f"{lng},{lat}" for lat, lng in points)

        def _fetch_matrix():
            url = f"{self.base_url}/table/v1/driving/{coord_str}"
            try:
                with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                    resp = _request_with_retry(
                        client,
                        "GET",
                        url,
                        max_retries=self.max_retries,
                        sleep_fn=self.sleep_fn,
                        params={"annotations": "distance,duration"},
                    )
                    data = resp.json()
                    distances = data.get("distances")
                    durations = data.get("durations")
                    if not distances or not durations:
                        return None
                    return distances, durations
            except Exception as exc:
                logger.debug("OSRM /table matrix unavailable: %s", exc)
                return None

        if self.transport is not None:
            return _fetch_matrix()

        import hashlib
        from app.services.cache_service import cache_service

        mhash = hashlib.sha256(f"{self.base_url}:{coord_str}".encode("utf-8")).hexdigest()[:24]
        cached = cache_service.get_or_load(f"osrm:matrix:{mhash}", _fetch_matrix, ttl_seconds=300)
        if not cached:
            return None
        return cached[0], cached[1]

    def match_gps_trace(
        self,
        points: Sequence[Tuple[float, float]],
        radiuses_m: Optional[Sequence[float]] = None,
    ) -> Optional[Tuple[float, float]]:
        """Map-match recent GPS breadcrumb trace to OSRM road network, returning latest matched (lat, lng)."""
        if len(points) < 2 or not self.circuit_breaker.can_execute():
            return None
        coord_str = ";".join(f"{lng},{lat}" for lat, lng in points[-10:])
        url = f"{self.base_url}/match/v1/driving/{coord_str}"
        params = {"overview": "false", "tidy": "true"}
        if radiuses_m and len(radiuses_m) >= len(points[-10:]):
            params["radiuses"] = ";".join(str(max(5.0, min(50.0, float(r)))) for r in radiuses_m[-10:])
        try:
            with httpx.Client(timeout=min(2.5, self.timeout_seconds), transport=self.transport) as client:
                resp = _request_with_retry(
                    client,
                    "GET",
                    url,
                    max_retries=0,
                    sleep_fn=self.sleep_fn,
                    params=params,
                )
                data = resp.json()
                tracepoints = data.get("tracepoints") or []
                for tp in reversed(tracepoints):
                    if tp and tp.get("location") and len(tp["location"]) >= 2:
                        lng, lat = float(tp["location"][0]), float(tp["location"][1])
                        return (round(lat, 6), round(lng, 6))
        except Exception as exc:
            logger.debug("OSRM map-match unavailable: %s", exc)
        return None
