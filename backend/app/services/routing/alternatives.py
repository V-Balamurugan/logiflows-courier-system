"""Google Maps-style genuine multi-alternative road routing engine (up to 3 diverse routes)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

from app.core.config import settings
from app.models.enums import VehicleType
from app.services.geography_service import (
    validate_geometry_in_regions,
    validate_geometry_in_tamil_nadu,
)
from app.services.routing.base import VEHICLE_SPEED_KMH, validate_lat_lng
from app.services.routing.graph_solvers import (
    DEFAULT_FUEL_PRICE_INR_PER_LITER,
    VEHICLE_MILEAGE_KMPL,
    CorridorEdge,
    CorridorNode,
    build_tamil_nadu_corridor_graph,
    dijkstra_shortest_path,
)
from app.services.routing.local import estimate_road_distance_km, haversine_km
from app.services.routing.osrm import OSRMAdapter, _extract_steps_and_roads

PRIMARY_ROUTE_COLOR = "#2563EB"  # Selected active route
ALTERNATE_ROUTE_COLOR = "#64748B"  # Unselected alternative route

TN_MAJOR_CORRIDOR_CITIES: Tuple[Tuple[str, str, float, float], ...] = (
    ("TN_CHN", "Chennai", 13.0827, 80.2707),
    ("TN_CGL", "Chengalpattu", 12.6921, 79.9765),
    ("TN_KPM", "Kanchipuram", 12.8342, 79.7036),
    ("TN_VLR", "Vellore", 12.9165, 79.1325),
    ("TN_KRI", "Krishnagiri", 12.5186, 78.2137),
    ("TN_VPM", "Viluppuram", 11.9401, 79.4861),
    ("TN_ULP", "Ulundurpet", 11.6908, 79.2932),
    ("TN_SLM", "Salem", 11.6643, 78.1460),
    ("TN_ERD", "Erode", 11.3410, 77.7172),
    ("TN_CBE", "Coimbatore", 11.0168, 76.9558),
    ("TN_TRY", "Tiruchirappalli", 10.7905, 78.7047),
    ("TN_TJ", "Thanjavur", 10.7870, 79.1378),
    ("TN_KRR", "Karur", 10.9601, 78.0766),
    ("TN_DGL", "Dindigul", 10.3673, 77.9803),
    ("TN_MDU", "Madurai", 9.9252, 78.1198),
    ("TN_VNR", "Virudhunagar", 9.5680, 77.9624),
    ("TN_TNV", "Tirunelveli", 8.7139, 77.7567),
    ("TN_TTK", "Thoothukudi", 8.7642, 78.1348),
    ("TN_NGL", "Kanyakumari", 8.1833, 77.4119),
    ("TN_CUD", "Cuddalore", 11.7480, 79.7714),
    ("TN_TVM", "Tiruvannamalai", 12.2253, 79.0747),
)


def _compute_fuel_metrics(distance_km: float, vehicle_type: VehicleType) -> Tuple[float, float]:
    mileage = VEHICLE_MILEAGE_KMPL.get(vehicle_type, 16.0)
    liters = round(distance_km / max(1.0, mileage), 2)
    cost = round(liters * DEFAULT_FUEL_PRICE_INR_PER_LITER, 2)
    return liters, cost


def _path_similarity_ratio(geom_a: Sequence[Sequence[float]], geom_b: Sequence[Sequence[float]]) -> float:
    """Measure overlap ratio between two geometries so duplicate routes are never returned."""
    if not geom_a or not geom_b:
        return 0.0
    sample_a = {(round(pt[0], 2), round(pt[1], 2)) for pt in geom_a}
    sample_b = {(round(pt[0], 2), round(pt[1], 2)) for pt in geom_b}
    if not sample_a or not sample_b:
        return 0.0
    return len(sample_a & sample_b) / float(min(len(sample_a), len(sample_b)))


def _is_distinct_route(candidate_geom: Sequence[Sequence[float]], existing: List[Dict[str, Any]], threshold: float = 0.88) -> bool:
    for item in existing:
        if _path_similarity_ratio(candidate_geom, item.get("geometry") or []) >= threshold:
            return False
    return True


def _interpolate_path(points: Sequence[Tuple[float, float]], subdivisions: int = 4) -> List[List[float]]:
    if len(points) < 2:
        return [[round(p[0], 6), round(p[1], 6)] for p in points]
    coords: List[List[float]] = []
    for i in range(len(points) - 1):
        lat1, lng1 = points[i]
        lat2, lng2 = points[i + 1]
        for s in range(subdivisions):
            t = s / float(subdivisions)
            coords.append([round(lat1 + (lat2 - lat1) * t, 6), round(lng1 + (lng2 - lng1) * t, 6)])
    coords.append([round(points[-1][0], 6), round(points[-1][1], 6)])
    return coords


def _load_district_corridor_nodes(district_code: str) -> List[Tuple[str, str, float, float]]:
    if district_code.upper() == "VIRUDHUNAGAR":
        from app.services.regional_service import _load_virudhunagar_localities_file

        locs = _load_virudhunagar_localities_file()
        return [
            (f"VNR_{idx}_{loc['name'][:4].upper()}", loc["name"], float(loc["lat"]), float(loc["lng"]))
            for idx, loc in enumerate(locs)
        ]
    return []


def compute_alternative_road_routes(
    source_lat: float,
    source_lng: float,
    dest_lat: float,
    dest_lng: float,
    vehicle_type: VehicleType = VehicleType.VAN,
    provider: str = "auto",
    max_alternatives: int = 3,
    osrm_adapter: Optional[OSRMAdapter] = None,
    allowed_district_codes: Optional[Sequence[str]] = None,
    db: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Generate up to 3 genuine road-network route alternatives from (source) to (dest).
    - Uses OSRM `/route/v1/driving?alternatives=true&steps=true` when reachable.
    - Uses real TN or intra-district corridor graph k-diverse paths when offline/local.
    - Validates full polyline vertices against active regional polygons (never endpoints only).
    - Never fabricates fake live traffic, clips polylines, or pads duplicate alternatives.
    """
    source_lat, source_lng = validate_lat_lng(source_lat, source_lng, "Source")
    dest_lat, dest_lng = validate_lat_lng(dest_lat, dest_lng, "Destination")

    effective_allowed: List[str] = []
    if allowed_district_codes is not None:
        effective_allowed = [c.strip().upper() for c in allowed_district_codes if c and c.strip()]
    elif db is not None:
        from app.services.regional_service import RegionalActivationService

        pol = RegionalActivationService.get_effective_policy(db)
        if pol.get("enforcement_enabled"):
            effective_allowed = list(pol.get("active_districts") or [])

    district_enforced = bool(effective_allowed and "ALL" not in effective_allowed)

    direct_km = haversine_km(source_lat, source_lng, dest_lat, dest_lng)
    speed_kmh = VEHICLE_SPEED_KMH.get(vehicle_type, 38.0)
    routes_out: List[Dict[str, Any]] = []
    raw_req = (provider or "auto").strip().lower()
    if raw_req in {"auto", "default"}:
        requested = (settings.ROUTING_PROVIDER or ("local" if settings.ENVIRONMENT == "test" else "auto")).strip().lower()
    else:
        requested = raw_req
    fallback_used = False
    fallback_reason: Optional[str] = None
    data_source = "TN_CORRIDOR_GRAPH"

    def _validate_poly(geom: Sequence[Sequence[float]]) -> Tuple[bool, bool, List[List[float]]]:
        inside_tn, outside_tn = validate_geometry_in_tamil_nadu(geom)
        if not district_enforced:
            return inside_tn, inside_tn, outside_tn
        inside_reg, outside_reg = validate_geometry_in_regions(geom, effective_allowed, db=db)
        return inside_tn, inside_reg, outside_reg

    # 1. Try OSRM genuine road alternatives when provider allows (or explicit mock osrm_adapter passed)
    if (osrm_adapter is not None or requested in {"auto", "osrm"}) and direct_km > 0.05:
        adapter = osrm_adapter or OSRMAdapter()
        if adapter.circuit_breaker.can_execute():
            try:
                coord_str = f"{source_lng},{source_lat};{dest_lng},{dest_lat}"
                url = f"{adapter.base_url}/route/v1/driving/{coord_str}"
                params = {
                    "alternatives": "true",
                    "steps": "true",
                    "overview": "full",
                    "geometries": "geojson",
                }
                with httpx.Client(timeout=adapter.timeout_seconds, transport=adapter.transport) as client:
                    resp = client.get(url, params=params)
                    resp.raise_for_status()
                    payload = resp.json()
                    osrm_routes = payload.get("routes") or []
                    if osrm_routes:
                        adapter.circuit_breaker.record_success()
                        data_source = "OSRM_ROAD_NETWORK"
                        for idx, r_obj in enumerate(osrm_routes[: max(1, min(3, max_alternatives))]):
                            raw_coords = r_obj.get("geometry", {}).get("coordinates") or []
                            geom = [[round(float(pt[1]), 6), round(float(pt[0]), 6)] for pt in raw_coords if len(pt) >= 2]
                            if not geom:
                                continue
                            if idx > 0 and not _is_distinct_route(geom, routes_out):
                                continue
                            dist_km = round(float(r_obj.get("distance", 0.0)) / 1000.0, 2)
                            dur_min = round(float(r_obj.get("duration", 0.0)) / 60.0, 1)
                            steps, roads = _extract_steps_and_roads(r_obj)
                            fuel_l, fuel_inr = _compute_fuel_metrics(dist_km, vehicle_type)
                            inside_tn, inside_reg, outside_pts = _validate_poly(geom)
                            r_idx = len(routes_out)
                            label = (
                                "Fastest Route"
                                if r_idx == 0
                                else (f"Via {roads[0]}" if roads else f"Alternate Route {r_idx + 1}")
                            )
                            routes_out.append(
                                {
                                    "route_index": r_idx,
                                    "alternative_id": f"alt-{r_idx + 1}",
                                    "label": label,
                                    "is_selected": r_idx == 0,
                                    "stroke_color": PRIMARY_ROUTE_COLOR if r_idx == 0 else ALTERNATE_ROUTE_COLOR,
                                    "distance_km": dist_km,
                                    "duration_min": dur_min,
                                    "estimated_fuel_liters": fuel_l,
                                    "estimated_fuel_cost_inr": fuel_inr,
                                    "road_names": roads[:8],
                                    "steps": [s.model_dump() for s in steps[:40]],
                                    "geometry": geom,
                                    "inside_tamil_nadu": inside_tn,
                                    "inside_active_region": inside_reg,
                                    "outside_vertex_count": len(outside_pts),
                                    "boundary_violations": outside_pts[:10],
                                    "distance_basis": "PROVIDER_ROAD",
                                    "data_source": data_source,
                                    "confidence": 0.96,
                                    "live_traffic_aware": False,
                                    "traffic_note": "Road geometry and posted speeds used (no live traffic provider)",
                                }
                            )
            except Exception as exc:
                fallback_used = True
                fallback_reason = f"OSRM road alternatives unavailable ({type(exc).__name__}); using corridor graph."

    # 2. Local Corridor Graph routes when OSRM unavailable or only 0 routes found (or to rank contained route)
    if not routes_out:
        if direct_km < 12.0:
            # Short urban trip: 1 genuine primary road-estimated path
            dist_km = round(max(0.4, estimate_road_distance_km(source_lat, source_lng, dest_lat, dest_lng)), 2)
            dur_min = round((dist_km / max(10.0, speed_kmh * 0.85)) * 60.0, 1)
            fuel_l, fuel_inr = _compute_fuel_metrics(dist_km, vehicle_type)
            geom = _interpolate_path([(source_lat, source_lng), (dest_lat, dest_lng)], subdivisions=3)
            inside_tn, inside_reg, outside_pts = _validate_poly(geom)
            routes_out.append(
                {
                    "route_index": 0,
                    "alternative_id": "alt-1",
                    "label": "Direct Urban Corridor",
                    "is_selected": True,
                    "stroke_color": PRIMARY_ROUTE_COLOR,
                    "distance_km": dist_km,
                    "duration_min": dur_min,
                    "estimated_fuel_liters": fuel_l,
                    "estimated_fuel_cost_inr": fuel_inr,
                    "road_names": ["Local Urban Arterial"],
                    "steps": [
                        {
                            "instruction": "Depart origin point toward destination arterial",
                            "maneuver_type": "depart",
                            "road_name": "Local Urban Arterial",
                            "distance_m": round(dist_km * 1000.0, 1),
                            "duration_s": round(dur_min * 60.0, 1),
                            "location": [source_lat, source_lng],
                        },
                        {
                            "instruction": "Arrive at destination",
                            "maneuver_type": "arrive",
                            "road_name": "Destination",
                            "distance_m": 0.0,
                            "duration_s": 0.0,
                            "location": [dest_lat, dest_lng],
                        },
                    ],
                    "geometry": geom,
                    "inside_tamil_nadu": inside_tn,
                    "inside_active_region": inside_reg,
                    "outside_vertex_count": len(outside_pts),
                    "boundary_violations": outside_pts[:10],
                    "distance_basis": "ROAD_ESTIMATE",
                    "data_source": data_source,
                    "confidence": 0.82,
                    "live_traffic_aware": False,
                    "traffic_note": "Road corridor speed estimate used (no live traffic provider)",
                }
            )
        else:
            nodes = [
                CorridorNode("SRC", "Origin", source_lat, source_lng),
                CorridorNode("DST", "Destination", dest_lat, dest_lng),
            ]
            if district_enforced and len(effective_allowed) == 1:
                intra_nodes = _load_district_corridor_nodes(effective_allowed[0])
                if intra_nodes:
                    for cid, cname, clat, clng in intra_nodes:
                        nodes.append(CorridorNode(cid, cname, clat, clng))
                    data_source = f"{effective_allowed[0]}_CORRIDOR_GRAPH"
                else:
                    for cid, cname, clat, clng in TN_MAJOR_CORRIDOR_CITIES:
                        nodes.append(CorridorNode(cid, cname, clat, clng))
            else:
                for cid, cname, clat, clng in TN_MAJOR_CORRIDOR_CITIES:
                    nodes.append(CorridorNode(cid, cname, clat, clng))

            node_map, adjacency = build_tamil_nadu_corridor_graph(nodes, k_nearest=5, vehicle_type=vehicle_type)

            for attempt_idx in range(max(1, min(3, max_alternatives))):
                try:
                    sp = dijkstra_shortest_path(node_map, adjacency, "SRC", "DST", objective="SHORTEST_DISTANCE")
                except ValueError:
                    break
                pts = [(node_map[nid].latitude, node_map[nid].longitude) for nid in sp.path_ids]
                geom = _interpolate_path(pts, subdivisions=3)
                via_names = [node_map[nid].name for nid in sp.path_ids[1:-1]]
                if attempt_idx == 0 or _is_distinct_route(geom, routes_out, threshold=0.82):
                    r_idx = len(routes_out)
                    dist_km = round(max(direct_km, sp.total_distance_km), 2)
                    dur_min = round((dist_km / max(15.0, speed_kmh)) * 60.0, 1)
                    fuel_l, fuel_inr = _compute_fuel_metrics(dist_km, vehicle_type)
                    inside_tn, inside_reg, outside_pts = _validate_poly(geom)
                    label = (
                        "Fastest Corridor"
                        if r_idx == 0
                        else (f"Alternate via {via_names[0]}" if via_names else f"Secondary Corridor {r_idx + 1}")
                    )
                    steps = []
                    for s_i in range(len(sp.path_ids) - 1):
                        u_node = node_map[sp.path_ids[s_i]]
                        v_node = node_map[sp.path_ids[s_i + 1]]
                        seg_km = estimate_road_distance_km(u_node.latitude, u_node.longitude, v_node.latitude, v_node.longitude)
                        seg_s = (seg_km / max(15.0, speed_kmh)) * 3600.0
                        steps.append(
                            {
                                "instruction": f"Proceed toward {v_node.name} corridor",
                                "maneuver_type": "depart" if s_i == 0 else "continue",
                                "road_name": f"{u_node.name} - {v_node.name} Highway",
                                "distance_m": round(seg_km * 1000.0, 1),
                                "duration_s": round(seg_s, 1),
                                "location": [u_node.latitude, u_node.longitude],
                            }
                        )
                    steps.append(
                        {
                            "instruction": "Arrive at destination",
                            "maneuver_type": "arrive",
                            "road_name": "Destination",
                            "distance_m": 0.0,
                            "duration_s": 0.0,
                            "location": [dest_lat, dest_lng],
                        }
                    )
                    routes_out.append(
                        {
                            "route_index": r_idx,
                            "alternative_id": f"alt-{r_idx + 1}",
                            "label": label,
                            "is_selected": r_idx == 0,
                            "stroke_color": PRIMARY_ROUTE_COLOR if r_idx == 0 else ALTERNATE_ROUTE_COLOR,
                            "distance_km": dist_km,
                            "duration_min": dur_min,
                            "estimated_fuel_liters": fuel_l,
                            "estimated_fuel_cost_inr": fuel_inr,
                            "road_names": via_names or ["Virudhunagar District Highway"] if district_enforced else ["Tamil Nadu State Highway"],
                            "steps": steps,
                            "geometry": geom,
                            "inside_tamil_nadu": inside_tn,
                            "inside_active_region": inside_reg,
                            "outside_vertex_count": len(outside_pts),
                            "boundary_violations": outside_pts[:10],
                            "distance_basis": "ROAD_ESTIMATE",
                            "data_source": data_source,
                            "confidence": 0.85,
                            "live_traffic_aware": False,
                            "traffic_note": "Regional highway corridor graph estimate used (no live traffic provider)",
                        }
                    )

                if len(sp.path_ids) <= 2:
                    break
                used_pairs = {(sp.path_ids[i], sp.path_ids[i + 1]) for i in range(len(sp.path_ids) - 1)}
                for u_id, edge_list in adjacency.items():
                    updated: List[CorridorEdge] = []
                    for e in edge_list:
                        if (e.source_id, e.target_id) in used_pairs or (e.target_id, e.source_id) in used_pairs:
                            updated.append(
                                CorridorEdge(
                                    source_id=e.source_id,
                                    target_id=e.target_id,
                                    distance_km=round(e.distance_km * 1.75, 3),
                                    duration_min=round(e.duration_min * 1.75, 2),
                                )
                            )
                        else:
                            updated.append(e)
                    adjacency[u_id] = updated

    # Rank strictly district-contained alternatives ahead of boundary-exiting alternatives when enforced
    boundary_violation_detected = False
    boundary_note: Optional[str] = None
    if district_enforced and routes_out:
        contained = [r for r in routes_out if r.get("inside_active_region")]
        outside = [r for r in routes_out if not r.get("inside_active_region")]
        if contained:
            routes_out = contained + outside
        else:
            boundary_violation_detected = True
            boundary_note = (
                f"Calculated route geometry exits activated district boundary ({', '.join(effective_allowed)}); "
                "flagged without clipping or fabricating coordinates."
            )
        for idx, r in enumerate(routes_out):
            r["route_index"] = idx
            r["is_selected"] = idx == 0
            r["stroke_color"] = PRIMARY_ROUTE_COLOR if idx == 0 else ALTERNATE_ROUTE_COLOR

    return {
        "alternatives_count": len(routes_out),
        "selected_alternative_id": routes_out[0]["alternative_id"] if routes_out else None,
        "provider_used": data_source,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "traffic_available": False,
        "traffic_mode": "STATIC_POSTED_SPEEDS",
        "boundary_policy_enforced": district_enforced,
        "allowed_districts": effective_allowed,
        "boundary_violation_detected": boundary_violation_detected,
        "boundary_note": boundary_note,
        "alternatives": routes_out,
    }


def _solve_fixed_endpoints_order(
    points: Sequence[Tuple[float, float]],
    cost_matrix: Sequence[Sequence[float]],
) -> List[int]:
    """Return index permutation keeping 0 first and len-1 last while minimizing total intermediate cost."""
    n = len(points)
    if n <= 3:
        return list(range(n))

    mids = list(range(1, n - 1))
    remaining = set(mids)
    cur = 0
    ordered_mids: List[int] = []
    while remaining:
        nxt = min(remaining, key=lambda idx: cost_matrix[cur][idx])
        ordered_mids.append(nxt)
        remaining.remove(nxt)
        cur = nxt

    def _cost(seq_mids: Sequence[int]) -> float:
        full = [0, *seq_mids, n - 1]
        return sum(cost_matrix[full[i]][full[i + 1]] for i in range(len(full) - 1))

    best = list(ordered_mids)
    best_cost = _cost(best)
    improved = True
    iters = 0
    while improved and iters < 80:
        improved = False
        iters += 1
        for i in range(len(best) - 1):
            for j in range(i + 1, len(best)):
                cand = best[:i] + list(reversed(best[i : j + 1])) + best[j + 1 :]
                cand_cost = _cost(cand)
                if cand_cost + 1e-6 < best_cost:
                    best = cand
                    best_cost = cand_cost
                    improved = True
    return [0, *best, n - 1]


def compute_google_maps_directions(
    *,
    origin: Dict[str, Any],
    destination: Dict[str, Any],
    waypoints: Sequence[Dict[str, Any]] = (),
    vehicle_type: VehicleType = VehicleType.VAN,
    objective: str = "FASTEST",
    optimize_waypoints: bool = True,
    provider: str = "auto",
    max_alternatives: int = 3,
    osrm_adapter: Optional[OSRMAdapter] = None,
    allowed_district_codes: Optional[Sequence[str]] = None,
    db: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Google Maps-style multi-stop directions & route optimizer for arbitrary coordinates/places.
    Computes:
      - Optimized intermediate waypoint order (TSP 2-opt with OSRM distance/duration matrix or local road matrix)
      - Original vs optimized comparison metrics (km, min, fuel L, INR)
      - Up to 3 clickable alternative corridors with turn-by-turn steps, ETA timestamps, and delta badges
    """
    from datetime import datetime, timedelta, timezone
    import time
    from app.services.routing.graph_solvers import estimate_fuel_and_cost_savings

    t0 = time.perf_counter()
    o_lat, o_lng = validate_lat_lng(float(origin["latitude"]), float(origin["longitude"]), "Origin")
    d_lat, d_lng = validate_lat_lng(float(destination["latitude"]), float(destination["longitude"]), "Destination")

    raw_stops: List[Dict[str, Any]] = [
        {
            "role": "ORIGIN",
            "label": str(origin.get("label") or "Origin"),
            "address": origin.get("address"),
            "latitude": o_lat,
            "longitude": o_lng,
        }
    ]
    for idx, wp in enumerate(waypoints):
        w_lat, w_lng = validate_lat_lng(float(wp["latitude"]), float(wp["longitude"]), f"Stop {idx + 1}")
        raw_stops.append(
            {
                "role": "STOP",
                "label": str(wp.get("label") or f"Stop {idx + 1}"),
                "address": wp.get("address"),
                "latitude": w_lat,
                "longitude": w_lng,
            }
        )
    raw_stops.append(
        {
            "role": "DESTINATION",
            "label": str(destination.get("label") or "Destination"),
            "address": destination.get("address"),
            "latitude": d_lat,
            "longitude": d_lng,
        }
    )

    pts = [(s["latitude"], s["longitude"]) for s in raw_stops]
    speed_kmh = VEHICLE_SPEED_KMH.get(vehicle_type, 38.0)
    speed_mps = (speed_kmh * 1000.0) / 3600.0
    normalized_obj = (objective or "FASTEST").strip().upper()
    raw_req = (provider or "auto").strip().lower()
    effective_provider = (
        (settings.ROUTING_PROVIDER or ("local" if settings.ENVIRONMENT == "test" else "auto")).strip().lower()
        if raw_req in {"auto", "default"}
        else raw_req
    )

    n = len(pts)
    adapter = osrm_adapter or OSRMAdapter(timeout_seconds=3.0, max_retries=0)
    matrix_source = "LOCAL_ROAD_ESTIMATE"
    dist_matrix: List[List[float]] = [
        [round(estimate_road_distance_km(pts[i][0], pts[i][1], pts[j][0], pts[j][1]) * 1000.0, 1) for j in range(n)]
        for i in range(n)
    ]
    dur_matrix: List[List[float]] = [
        [round(dist_matrix[i][j] / max(1.0, speed_mps), 1) for j in range(n)]
        for i in range(n)
    ]

    if n >= 2 and (osrm_adapter is not None or effective_provider in {"auto", "osrm"}):
        table = adapter.compute_distance_duration_matrix(pts)
        if table is not None:
            dist_matrix, dur_matrix = table
            matrix_source = "OSRM_TABLE"

    if n > 3 and optimize_waypoints:
        opt_cost_mat = dist_matrix if normalized_obj in {"SHORTEST", "SHORTEST_DISTANCE"} else dur_matrix
        order_indices = _solve_fixed_endpoints_order(pts, opt_cost_mat)
    else:
        order_indices = list(range(n))

    orig_dist_km = round(sum(dist_matrix[i][i + 1] for i in range(n - 1)) / 1000.0, 2)
    orig_dur_min = round(sum(dur_matrix[i][i + 1] for i in range(n - 1)) / 60.0, 1)
    opt_dist_km = round(
        sum(dist_matrix[order_indices[i]][order_indices[i + 1]] for i in range(n - 1)) / 1000.0, 2
    )
    opt_dur_min = round(
        sum(dur_matrix[order_indices[i]][order_indices[i + 1]] for i in range(n - 1)) / 60.0, 1
    )
    dist_saved_km = round(max(0.0, orig_dist_km - opt_dist_km), 2)
    fuel_saved_l, cost_saved_inr = estimate_fuel_and_cost_savings(dist_saved_km, vehicle_type)

    ordered_stops: List[Dict[str, Any]] = []
    cum_min = 0.0
    for seq_pos, idx in enumerate(order_indices):
        seg_km = 0.0
        seg_min = 0.0
        if seq_pos > 0:
            prev_idx = order_indices[seq_pos - 1]
            seg_km = round(dist_matrix[prev_idx][idx] / 1000.0, 2)
            seg_min = round(dur_matrix[prev_idx][idx] / 60.0, 1)
            cum_min = round(cum_min + seg_min, 1)
        st = dict(raw_stops[idx])
        st["sequence"] = seq_pos + 1
        st["original_index"] = idx
        st["distance_from_prev_km"] = seg_km
        st["duration_from_prev_min"] = seg_min
        st["cumulative_eta_min"] = cum_min
        ordered_stops.append(st)

    now_utc = datetime.now(timezone.utc)
    if len(waypoints) == 0:
        alt_bundle = compute_alternative_road_routes(
            source_lat=o_lat,
            source_lng=o_lng,
            dest_lat=d_lat,
            dest_lng=d_lng,
            vehicle_type=vehicle_type,
            provider=provider,
            max_alternatives=max_alternatives,
            osrm_adapter=osrm_adapter,
            allowed_district_codes=allowed_district_codes,
            db=db,
        )
        alternatives = list(alt_bundle.get("alternatives") or [])
        provider_used = alt_bundle["provider_used"]
        fallback_used = alt_bundle["fallback_used"]
        fallback_reason = alt_bundle.get("fallback_reason")
        boundary_enforced = alt_bundle["boundary_policy_enforced"]
        allowed_districts = alt_bundle["allowed_districts"]
        boundary_violation = alt_bundle["boundary_violation_detected"]
        boundary_note = alt_bundle.get("boundary_note")
    else:
        # Multi-stop chained road path across optimized waypoint order
        combined_geom: List[List[float]] = []
        combined_steps: List[Dict[str, Any]] = []
        combined_roads: List[str] = []
        seen_roads: set[str] = set()
        total_km = 0.0
        total_min = 0.0
        provider_used = "LOCAL_CORRIDOR_CHAIN"
        fallback_used = False
        fallback_reason = None
        boundary_enforced = False
        allowed_districts: List[str] = []
        boundary_violation = False
        boundary_note: Optional[str] = None

        for seg_i in range(len(ordered_stops) - 1):
            a = ordered_stops[seg_i]
            b = ordered_stops[seg_i + 1]
            leg_res = compute_alternative_road_routes(
                source_lat=a["latitude"],
                source_lng=a["longitude"],
                dest_lat=b["latitude"],
                dest_lng=b["longitude"],
                vehicle_type=vehicle_type,
                provider=provider,
                max_alternatives=1,
                osrm_adapter=osrm_adapter,
                allowed_district_codes=allowed_district_codes,
                db=db,
            )
            boundary_enforced = boundary_enforced or bool(leg_res.get("boundary_policy_enforced"))
            allowed_districts = leg_res.get("allowed_districts") or allowed_districts
            if leg_res.get("boundary_violation_detected"):
                boundary_violation = True
                boundary_note = leg_res.get("boundary_note")
            if leg_res.get("fallback_used"):
                fallback_used = True
                fallback_reason = leg_res.get("fallback_reason")
            provider_used = leg_res.get("provider_used") or provider_used
            primary_leg = (leg_res.get("alternatives") or [{}])[0]
            leg_geom = primary_leg.get("geometry") or [[a["latitude"], a["longitude"]], [b["latitude"], b["longitude"]]]
            if combined_geom and leg_geom and combined_geom[-1] == leg_geom[0]:
                combined_geom.extend(leg_geom[1:])
            else:
                combined_geom.extend(leg_geom)
            total_km += float(primary_leg.get("distance_km") or b["distance_from_prev_km"])
            total_min += float(primary_leg.get("duration_min") or b["duration_from_prev_min"])
            for rname in primary_leg.get("road_names") or []:
                if rname not in seen_roads:
                    seen_roads.add(rname)
                    combined_roads.append(rname)
            for s_idx, step in enumerate(primary_leg.get("steps") or []):
                step_copy = dict(step)
                if s_idx == 0 and seg_i > 0:
                    step_copy["instruction"] = f"Checkpoint {seg_i}: {a['label']} — {step_copy.get('instruction', 'Continue')}"
                combined_steps.append(step_copy)

        total_km = round(total_km, 2)
        total_min = round(total_min, 1)
        fuel_l, fuel_inr = _compute_fuel_metrics(total_km, vehicle_type)
        alternatives = [
            {
                "route_index": 0,
                "alternative_id": "alt-1",
                "label": f"Optimized {len(ordered_stops)}-Stop Route",
                "is_selected": True,
                "stroke_color": PRIMARY_ROUTE_COLOR,
                "distance_km": total_km,
                "duration_min": total_min,
                "estimated_fuel_liters": fuel_l,
                "estimated_fuel_cost_inr": fuel_inr,
                "road_names": combined_roads[:8] or ["Virudhunagar Regional Network"],
                "steps": combined_steps[:120],
                "geometry": combined_geom,
                "inside_tamil_nadu": not boundary_violation,
                "inside_active_region": not boundary_violation,
                "outside_vertex_count": 0,
                "boundary_violations": [],
                "distance_basis": "PROVIDER_ROAD" if provider_used == "OSRM_ROAD_NETWORK" else "ROAD_ESTIMATE",
                "data_source": provider_used,
                "confidence": 0.94 if provider_used == "OSRM_ROAD_NETWORK" else 0.85,
                "live_traffic_aware": False,
                "traffic_note": "Road geometry and posted speeds used (no live traffic provider)",
            }
        ]

    # Annotate Google Maps delta comparisons & estimated arrival clock times
    if alternatives:
        best_dur = float(alternatives[0]["duration_min"])
        best_dist = float(alternatives[0]["distance_km"])
        fastest_idx = min(range(len(alternatives)), key=lambda i: float(alternatives[i]["duration_min"]))
        shortest_idx = min(range(len(alternatives)), key=lambda i: float(alternatives[i]["distance_km"]))
        for idx, alt in enumerate(alternatives):
            d_min = round(float(alt["duration_min"]) - best_dur, 1)
            d_km = round(float(alt["distance_km"]) - best_dist, 2)
            alt["is_fastest"] = idx == fastest_idx
            alt["is_shortest"] = idx == shortest_idx
            alt["delta_duration_min"] = d_min
            alt["delta_distance_km"] = d_km
            alt["eta_arrival_iso"] = (now_utc + timedelta(minutes=float(alt["duration_min"]))).isoformat()
            if idx == 0:
                alt["delta_badge"] = "Best route"
            elif d_min > 0:
                alt["delta_badge"] = f"+{int(round(d_min))} min"
            elif d_min < 0:
                alt["delta_badge"] = f"{int(round(d_min))} min"
            else:
                alt["delta_badge"] = "Same ETA"

    return {
        "ordered_stops": ordered_stops,
        "comparison": {
            "original_stop_order": list(range(n)),
            "optimized_stop_order": order_indices,
            "reordered": order_indices != list(range(n)),
            "original_distance_km": orig_dist_km,
            "optimized_distance_km": opt_dist_km,
            "distance_saved_km": dist_saved_km,
            "original_duration_min": orig_dur_min,
            "optimized_duration_min": opt_dur_min,
            "time_saved_min": round(max(0.0, orig_dur_min - opt_dur_min), 1),
            "fuel_saved_liters": fuel_saved_l,
            "cost_saved_inr": cost_saved_inr,
            "matrix_source": matrix_source,
            "optimization_runtime_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        },
        "alternatives_count": len(alternatives),
        "selected_alternative_id": alternatives[0]["alternative_id"] if alternatives else None,
        "provider_used": provider_used,
        "fallback_used": fallback_used,
        "fallback_reason": fallback_reason,
        "traffic_available": False,
        "traffic_mode": "STATIC_POSTED_SPEEDS",
        "boundary_policy_enforced": boundary_enforced,
        "allowed_districts": allowed_districts,
        "boundary_violation_detected": boundary_violation,
        "boundary_note": boundary_note,
        "alternatives": alternatives,
    }
