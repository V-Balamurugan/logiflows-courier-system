"""Weighted graph shortest-path solvers (Dijkstra, A*) and multi-vehicle capacitated dispatch planner."""
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
import heapq
import math
from typing import Dict, List, Optional, Sequence, Set, Tuple

from app.models.enums import VehicleStatus, VehicleType
from app.services.geography_service import point_in_tamil_nadu
from app.services.routing.base import DEFAULT_ROAD_TORTUOSITY, VEHICLE_SPEED_KMH
from app.services.routing.local import haversine_km


VEHICLE_MILEAGE_KMPL: Dict[VehicleType, float] = {
    VehicleType.BIKE: 48.0,
    VehicleType.MOTORCYCLE: 45.0,
    VehicleType.SCOOTER: 42.0,
    VehicleType.THREE_WHEELER: 28.0,
    VehicleType.VAN: 16.0,
    VehicleType.LIGHT_COMMERCIAL: 14.0,
    VehicleType.MINI_TRUCK: 12.0,
    VehicleType.MEDIUM_TRUCK: 8.5,
    VehicleType.TRUCK: 6.5,
    VehicleType.HEAVY_TRUCK: 4.5,
    VehicleType.CONTAINER_TRUCK: 3.8,
}

DEFAULT_FUEL_PRICE_INR_PER_LITER = 96.0


@dataclass(frozen=True)
class CorridorNode:
    """Graph vertex representing a Tamil Nadu logistics city, hub, or branch."""

    node_id: str
    name: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class CorridorEdge:
    """Directed or undirected weighted edge representing a road link."""

    source_id: str
    target_id: str
    distance_km: float
    duration_min: float


@dataclass
class ShortestPathResult:
    algorithm: str
    path_ids: List[str]
    total_distance_km: float
    total_duration_min: float
    edges_explored: int


def build_tamil_nadu_corridor_graph(
    nodes: Sequence[CorridorNode],
    k_nearest: int = 4,
    vehicle_type: VehicleType = VehicleType.VAN,
) -> Tuple[Dict[str, CorridorNode], Dict[str, List[CorridorEdge]]]:
    """
    Construct a Tamil Nadu validated road-corridor adjacency graph using Haversine * tortuosity weights.
    Connects each node to its k nearest neighbors plus ensures global bidirectional edges.
    """
    node_map: Dict[str, CorridorNode] = {}
    adjacency: Dict[str, List[CorridorEdge]] = {}
    speed = VEHICLE_SPEED_KMH.get(vehicle_type, 38.0)

    for n in nodes:
        if not point_in_tamil_nadu(n.latitude, n.longitude):
            raise ValueError(f"Corridor node {n.node_id} ({n.latitude}, {n.longitude}) is outside Tamil Nadu bounds.")
        node_map[n.node_id] = n
        adjacency[n.node_id] = []

    seen_pairs = set()
    node_list = list(node_map.values())
    for i, a in enumerate(node_list):
        dists: List[Tuple[float, CorridorNode]] = []
        for j, b in enumerate(node_list):
            if i == j:
                continue
            d_km = haversine_km(a.latitude, a.longitude, b.latitude, b.longitude) * DEFAULT_ROAD_TORTUOSITY
            dists.append((d_km, b))
        dists.sort(key=lambda x: x[0])
        for d_km, b in dists[: max(1, min(k_nearest, len(dists)))]:
            for u, v in ((a.node_id, b.node_id), (b.node_id, a.node_id)):
                if (u, v) not in seen_pairs:
                    seen_pairs.add((u, v))
                    dur_min = (d_km / max(5.0, speed)) * 60.0
                    adjacency[u].append(
                        CorridorEdge(
                            source_id=u,
                            target_id=v,
                            distance_km=round(d_km, 3),
                            duration_min=round(dur_min, 2),
                        )
                    )
    return node_map, adjacency


def dijkstra_shortest_path(
    node_map: Dict[str, CorridorNode],
    adjacency: Dict[str, List[CorridorEdge]],
    start_id: str,
    goal_id: str,
    objective: str = "SHORTEST_DISTANCE",
) -> ShortestPathResult:
    """Compute shortest path across a weighted corridor graph via Dijkstra's algorithm."""
    if start_id not in node_map or goal_id not in node_map:
        raise ValueError("Start or goal node missing from corridor graph.")
    if start_id == goal_id:
        return ShortestPathResult("DIJKSTRA", [start_id], 0.0, 0.0, 0)

    use_time = objective.upper() == "FASTEST"
    pq: List[Tuple[float, str]] = [(0.0, start_id)]
    best_cost: Dict[str, float] = {start_id: 0.0}
    dist_map: Dict[str, float] = {start_id: 0.0}
    time_map: Dict[str, float] = {start_id: 0.0}
    parent: Dict[str, Optional[str]] = {start_id: None}
    explored = 0

    while pq:
        curr_cost, u = heapq.heappop(pq)
        if curr_cost > best_cost.get(u, math.inf):
            continue
        explored += 1
        if u == goal_id:
            break
        for edge in adjacency.get(u, []):
            step_cost = edge.duration_min if use_time else edge.distance_km
            cand = curr_cost + step_cost
            if cand < best_cost.get(edge.target_id, math.inf):
                best_cost[edge.target_id] = cand
                dist_map[edge.target_id] = dist_map[u] + edge.distance_km
                time_map[edge.target_id] = time_map[u] + edge.duration_min
                parent[edge.target_id] = u
                heapq.heappush(pq, (cand, edge.target_id))

    if goal_id not in parent:
        raise ValueError(f"No connected corridor path found between {start_id} and {goal_id}.")

    path: List[str] = []
    cur: Optional[str] = goal_id
    while cur is not None:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    return ShortestPathResult(
        algorithm="DIJKSTRA",
        path_ids=path,
        total_distance_km=round(dist_map[goal_id], 2),
        total_duration_min=round(time_map[goal_id], 1),
        edges_explored=explored,
    )


def astar_shortest_path(
    node_map: Dict[str, CorridorNode],
    adjacency: Dict[str, List[CorridorEdge]],
    start_id: str,
    goal_id: str,
    objective: str = "SHORTEST_DISTANCE",
    max_speed_kmh: float = 48.0,
) -> ShortestPathResult:
    """Compute admissible-heuristic A* shortest path using geodesic Haversine lower bound."""
    if start_id not in node_map or goal_id not in node_map:
        raise ValueError("Start or goal node missing from corridor graph.")
    if start_id == goal_id:
        return ShortestPathResult("A_STAR", [start_id], 0.0, 0.0, 0)

    goal_node = node_map[goal_id]
    use_time = objective.upper() == "FASTEST"

    def _heuristic(nid: str) -> float:
        n = node_map[nid]
        straight_km = haversine_km(n.latitude, n.longitude, goal_node.latitude, goal_node.longitude)
        if use_time:
            return (straight_km / max(10.0, max_speed_kmh)) * 60.0
        return straight_km

    open_heap: List[Tuple[float, str]] = [(_heuristic(start_id), start_id)]
    g_score: Dict[str, float] = {start_id: 0.0}
    dist_map: Dict[str, float] = {start_id: 0.0}
    time_map: Dict[str, float] = {start_id: 0.0}
    parent: Dict[str, Optional[str]] = {start_id: None}
    explored = 0

    while open_heap:
        _, u = heapq.heappop(open_heap)
        explored += 1
        if u == goal_id:
            break
        for edge in adjacency.get(u, []):
            step_cost = edge.duration_min if use_time else edge.distance_km
            tentative_g = g_score[u] + step_cost
            if tentative_g < g_score.get(edge.target_id, math.inf):
                parent[edge.target_id] = u
                g_score[edge.target_id] = tentative_g
                dist_map[edge.target_id] = dist_map[u] + edge.distance_km
                time_map[edge.target_id] = time_map[u] + edge.duration_min
                f_score = tentative_g + _heuristic(edge.target_id)
                heapq.heappush(open_heap, (f_score, edge.target_id))

    if goal_id not in parent:
        raise ValueError(f"No connected corridor path found between {start_id} and {goal_id}.")

    path: List[str] = []
    cur: Optional[str] = goal_id
    while cur is not None:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    return ShortestPathResult(
        algorithm="A_STAR",
        path_ids=path,
        total_distance_km=round(dist_map[goal_id], 2),
        total_duration_min=round(time_map[goal_id], 1),
        edges_explored=explored,
    )


def estimate_fuel_and_cost_savings(
    distance_saved_km: float,
    vehicle_type: VehicleType,
    fuel_price_inr_per_liter: float = DEFAULT_FUEL_PRICE_INR_PER_LITER,
) -> Tuple[float, float]:
    """Compute actual fuel liters saved and INR savings from distance saved and vehicle mileage."""
    if distance_saved_km <= 0.0:
        return (0.0, 0.0)
    mileage = VEHICLE_MILEAGE_KMPL.get(vehicle_type, 16.0)
    fuel_saved = round(distance_saved_km / max(1.0, mileage), 2)
    cost_saved = round(fuel_saved * fuel_price_inr_per_liter, 2)
    return (fuel_saved, cost_saved)


@dataclass
class DispatchCandidateParcel:
    parcel_id: int
    tracking_number: str
    weight_kg: float
    latitude: Optional[float]
    longitude: Optional[float]
    priority: str = "NORMAL"


@dataclass
class DispatchCandidateVehicle:
    vehicle_id: int
    vehicle_number: str
    vehicle_type: VehicleType
    max_weight_kg: float
    status: VehicleStatus = VehicleStatus.AVAILABLE


@dataclass
class MultiVehiclePlanItem:
    vehicle_id: int
    vehicle_number: str
    vehicle_type: str
    assigned_parcel_ids: List[int] = field(default_factory=list)
    total_weight_kg: float = 0.0
    max_weight_kg: float = 0.0
    utilization_pct: float = 0.0


@dataclass
class UnassignedParcelReason:
    parcel_id: int
    tracking_number: str
    reason_code: str
    explanation: str


def plan_multi_vehicle_dispatch(
    vehicles: Sequence[DispatchCandidateVehicle],
    parcels: Sequence[DispatchCandidateParcel],
) -> Tuple[List[MultiVehiclePlanItem], List[UnassignedParcelReason]]:
    """
    Capacitated multi-vehicle allocation respecting Tamil Nadu coordinates and payload limits.
    Never silently discards unassignable parcels; returns explicit reason codes.
    """
    usable_vehicles = sorted(
        [v for v in vehicles if v.status == VehicleStatus.AVAILABLE and v.max_weight_kg > 0],
        key=lambda v: v.max_weight_kg,
        reverse=True,
    )
    bins = [
        MultiVehiclePlanItem(
            vehicle_id=v.vehicle_id,
            vehicle_number=v.vehicle_number,
            vehicle_type=v.vehicle_type.value,
            max_weight_kg=float(v.max_weight_kg),
        )
        for v in usable_vehicles
    ]
    max_single_cap = max((b.max_weight_kg for b in bins), default=0.0)

    # Prioritize urgent parcels then heavier weights for clean First-Fit Decreasing bin packing
    priority_rank = {"URGENT": 0, "EXPRESS": 1, "HEAVY": 2, "NORMAL": 3}
    sorted_parcels = sorted(
        parcels,
        key=lambda p: (priority_rank.get(p.priority.upper(), 3), -float(p.weight_kg)),
    )

    unassigned: List[UnassignedParcelReason] = []
    for p in sorted_parcels:
        if p.latitude is None or p.longitude is None or not point_in_tamil_nadu(p.latitude, p.longitude):
            unassigned.append(
                UnassignedParcelReason(
                    parcel_id=p.parcel_id,
                    tracking_number=p.tracking_number,
                    reason_code="OUTSIDE_TAMIL_NADU",
                    explanation=f"Parcel {p.tracking_number} lacks valid Tamil Nadu coordinates.",
                )
            )
            continue

        if not bins or p.weight_kg > max_single_cap:
            unassigned.append(
                UnassignedParcelReason(
                    parcel_id=p.parcel_id,
                    tracking_number=p.tracking_number,
                    reason_code="EXCEEDS_MAX_VEHICLE_PAYLOAD",
                    explanation=f"Weight {p.weight_kg:.1f} kg exceeds max available fleet capacity ({max_single_cap:.1f} kg).",
                )
            )
            continue

        placed = False
        for b in bins:
            if b.total_weight_kg + p.weight_kg <= b.max_weight_kg:
                b.assigned_parcel_ids.append(p.parcel_id)
                b.total_weight_kg = round(b.total_weight_kg + float(p.weight_kg), 2)
                b.utilization_pct = round((b.total_weight_kg / b.max_weight_kg) * 100.0, 1)
                placed = True
                break

        if not placed:
            unassigned.append(
                UnassignedParcelReason(
                    parcel_id=p.parcel_id,
                    tracking_number=p.tracking_number,
                    reason_code="NO_AVAILABLE_VEHICLE_CAPACITY",
                    explanation=f"All {len(bins)} available vehicles are filled below {p.weight_kg:.1f} kg remaining capacity.",
                )
            )

    active_bins = [b for b in bins if b.assigned_parcel_ids]
    return active_bins, unassigned


def _dijkstra_with_blocks(
    node_map: Dict[str, CorridorNode],
    adjacency: Dict[str, List[CorridorEdge]],
    start_id: str,
    goal_id: str,
    use_time: bool,
    blocked_nodes: Set[str],
    blocked_edges: Set[Tuple[str, str]],
) -> Optional[Tuple[List[str], float, float, int]]:
    """Internal blocked-graph Dijkstra used by Yen's K-shortest loopless path algorithm."""
    if start_id in blocked_nodes or goal_id in blocked_nodes:
        return None
    pq: List[Tuple[float, str]] = [(0.0, start_id)]
    best_cost: Dict[str, float] = {start_id: 0.0}
    dist_map: Dict[str, float] = {start_id: 0.0}
    time_map: Dict[str, float] = {start_id: 0.0}
    parent: Dict[str, Optional[str]] = {start_id: None}
    explored = 0

    while pq:
        curr_cost, u = heapq.heappop(pq)
        if curr_cost > best_cost.get(u, math.inf):
            continue
        explored += 1
        if u == goal_id:
            path: List[str] = []
            cur: Optional[str] = goal_id
            while cur is not None:
                path.append(cur)
                cur = parent[cur]
            path.reverse()
            return path, round(dist_map[goal_id], 2), round(time_map[goal_id], 1), explored

        for edge in adjacency.get(u, []):
            if edge.target_id in blocked_nodes or (u, edge.target_id) in blocked_edges:
                continue
            step_cost = edge.duration_min if use_time else edge.distance_km
            cand = curr_cost + step_cost
            if cand < best_cost.get(edge.target_id, math.inf):
                best_cost[edge.target_id] = cand
                dist_map[edge.target_id] = dist_map[u] + edge.distance_km
                time_map[edge.target_id] = time_map[u] + edge.duration_min
                parent[edge.target_id] = u
                heapq.heappush(pq, (cand, edge.target_id))
    return None


def yens_k_shortest_paths(
    node_map: Dict[str, CorridorNode],
    adjacency: Dict[str, List[CorridorEdge]],
    start_id: str,
    goal_id: str,
    k: int = 3,
    objective: str = "SHORTEST_DISTANCE",
) -> List[ShortestPathResult]:
    """
    Compute up to K shortest loopless corridor paths using Yen's algorithm.
    Time complexity: O(K * |V| * (|E| + |V| log |V|)).
    """
    if start_id not in node_map or goal_id not in node_map:
        raise ValueError("Start or goal node missing from corridor graph.")
    if start_id == goal_id:
        return [ShortestPathResult("YENS_K_SHORTEST", [start_id], 0.0, 0.0, 0)]
    if k < 1:
        return []

    use_time = objective.upper() == "FASTEST"
    first = _dijkstra_with_blocks(node_map, adjacency, start_id, goal_id, use_time, set(), set())
    if first is None:
        return []

    def _edge_lookup(u: str, v: str) -> Optional[CorridorEdge]:
        for e in adjacency.get(u, []):
            if e.target_id == v:
                return e
        return None

    accepted: List[ShortestPathResult] = [
        ShortestPathResult(
            algorithm="YENS_K_SHORTEST",
            path_ids=first[0],
            total_distance_km=first[1],
            total_duration_min=first[2],
            edges_explored=first[3],
        )
    ]
    candidates: List[Tuple[float, Tuple[str, ...], float, float, int]] = []
    seen_paths: Set[Tuple[str, ...]] = {tuple(first[0])}

    for _ in range(1, k):
        prev_path = accepted[-1].path_ids
        for spur_idx in range(len(prev_path) - 1):
            spur_node = prev_path[spur_idx]
            root_path = prev_path[: spur_idx + 1]

            blocked_edges: Set[Tuple[str, str]] = set()
            for ap in accepted:
                if len(ap.path_ids) > spur_idx and ap.path_ids[: spur_idx + 1] == root_path:
                    blocked_edges.add((ap.path_ids[spur_idx], ap.path_ids[spur_idx + 1]))

            blocked_nodes: Set[str] = set(root_path[:-1])
            spur_res = _dijkstra_with_blocks(
                node_map, adjacency, spur_node, goal_id, use_time, blocked_nodes, blocked_edges
            )
            if spur_res is None:
                continue

            total_path = root_path[:-1] + spur_res[0]
            path_key = tuple(total_path)
            if path_key in seen_paths:
                continue

            root_dist = 0.0
            root_time = 0.0
            valid = True
            for i in range(len(root_path) - 1):
                edge = _edge_lookup(root_path[i], root_path[i + 1])
                if edge is None:
                    valid = False
                    break
                root_dist += edge.distance_km
                root_time += edge.duration_min
            if not valid:
                continue

            tot_dist = round(root_dist + spur_res[1], 2)
            tot_time = round(root_time + spur_res[2], 1)
            score = tot_time if use_time else tot_dist
            seen_paths.add(path_key)
            heapq.heappush(candidates, (score, path_key, tot_dist, tot_time, spur_res[3]))

        if not candidates:
            break
        _, best_key, tot_dist, tot_time, exp_cnt = heapq.heappop(candidates)
        accepted.append(
            ShortestPathResult(
                algorithm="YENS_K_SHORTEST",
                path_ids=list(best_key),
                total_distance_km=tot_dist,
                total_duration_min=tot_time,
                edges_explored=exp_cnt,
            )
        )
    return accepted


@dataclass(frozen=True)
class HubGraphEdge:
    """Directed hub-to-hub edge reflecting schedule windows, cost, capacity, and handling delays."""

    origin_hub_id: int
    dest_hub_id: int
    road_distance_km: float
    estimated_duration_min: float
    transportation_cost_inr: float = 0.0
    handling_delay_min: float = 20.0
    departure_times: Tuple[str, ...] = ()
    max_weight_kg: float = 1500.0
    max_volume_cbm: float = 12.0
    reliability_score: float = 0.95
    is_active: bool = True


@dataclass(frozen=True)
class HubHopPlan:
    origin_hub_id: int
    dest_hub_id: int
    road_distance_km: float
    estimated_duration_min: float
    handling_delay_min: float
    transportation_cost_inr: float
    scheduled_departure_at: datetime
    scheduled_arrival_at: datetime


@dataclass
class ScheduledHubPathResult:
    model_type: str  # SAME_HUB | DIRECT_HUB_TO_HUB | MULTI_HOP_REGIONAL
    hop_hub_ids: List[int]
    hops: List[HubHopPlan]
    total_distance_km: float
    total_duration_min: float
    total_cost_inr: float
    estimated_arrival_at: datetime
    edges_explored: int


def next_scheduled_departure(ready_at: datetime, departure_times: Sequence[str]) -> datetime:
    """Resolve earliest scheduled departure >= ready_at from HH:MM slots (or ready_at when unscheduled)."""
    base = ready_at if ready_at.tzinfo else ready_at.replace(tzinfo=timezone.utc)
    if not departure_times:
        return base

    parsed_slots: List[Tuple[int, int]] = []
    for raw in departure_times:
        parts = str(raw).strip().split(":")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            hh, mm = int(parts[0]), int(parts[1])
            if 0 <= hh <= 23 and 0 <= mm <= 59:
                parsed_slots.append((hh, mm))
    if not parsed_slots:
        return base

    parsed_slots.sort()
    for day_offset in (0, 1):
        day_base = (base + timedelta(days=day_offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        for hh, mm in parsed_slots:
            cand = day_base.replace(hour=hh, minute=mm)
            if cand >= base:
                return cand
    return base


def earliest_arrival_hub_route(
    edges: Sequence[HubGraphEdge],
    origin_hub_id: int,
    dest_hub_id: int,
    ready_at: Optional[datetime] = None,
    weight_kg: float = 1.0,
    volume_cbm: float = 0.01,
    priority: str = "NORMAL",
    objective: str = "EARLIEST_ARRIVAL",
) -> ScheduledHubPathResult:
    """
    Time-dependent Dijkstra over HubGraphEdge network honoring departure schedules,
    handling delays, capacity constraints, and direct-vs-regional hop selection.
    """
    start_ts = ready_at or datetime.now(timezone.utc)
    if start_ts.tzinfo is None:
        start_ts = start_ts.replace(tzinfo=timezone.utc)

    if origin_hub_id == dest_hub_id:
        return ScheduledHubPathResult(
            model_type="SAME_HUB",
            hop_hub_ids=[origin_hub_id],
            hops=[],
            total_distance_km=0.0,
            total_duration_min=0.0,
            total_cost_inr=0.0,
            estimated_arrival_at=start_ts,
            edges_explored=0,
        )

    adj: Dict[int, List[HubGraphEdge]] = {}
    for e in edges:
        if not e.is_active:
            continue
        if weight_kg > e.max_weight_kg or volume_cbm > e.max_volume_cbm:
            continue
        adj.setdefault(e.origin_hub_id, []).append(e)

    obj = objective.upper()
    ignore_wait = priority.upper() == "EXPRESS"
    pq: List[Tuple[float, int]] = [(0.0, origin_hub_id)]
    best_metric: Dict[int, float] = {origin_hub_id: 0.0}
    arrival_at: Dict[int, datetime] = {origin_hub_id: start_ts}
    dist_map: Dict[int, float] = {origin_hub_id: 0.0}
    cost_map: Dict[int, float] = {origin_hub_id: 0.0}
    parent_hop: Dict[int, Optional[Tuple[int, HubHopPlan]]] = {origin_hub_id: None}
    explored = 0

    while pq:
        metric, u = heapq.heappop(pq)
        if metric > best_metric.get(u, math.inf):
            continue
        explored += 1
        if u == dest_hub_id:
            break

        u_ready = arrival_at[u]
        for edge in adj.get(u, []):
            dep = u_ready if ignore_wait else next_scheduled_departure(u_ready, edge.departure_times)
            arr = dep + timedelta(minutes=float(edge.estimated_duration_min) + float(edge.handling_delay_min))
            elapsed_min = max(0.0, (arr - start_ts).total_seconds() / 60.0)
            cand_dist = dist_map[u] + float(edge.road_distance_km)
            cand_cost = cost_map[u] + float(edge.transportation_cost_inr)

            if obj == "LOWEST_COST":
                cand_metric = cand_cost + elapsed_min * 0.05
            elif obj == "SHORTEST_DISTANCE":
                cand_metric = cand_dist
            else:
                # Slight tie-break favoring fewer unreliable hops and lower cost
                cand_metric = elapsed_min + max(0.0, (1.0 - float(edge.reliability_score)) * 15.0)

            if cand_metric < best_metric.get(edge.dest_hub_id, math.inf):
                best_metric[edge.dest_hub_id] = cand_metric
                arrival_at[edge.dest_hub_id] = arr
                dist_map[edge.dest_hub_id] = cand_dist
                cost_map[edge.dest_hub_id] = cand_cost
                parent_hop[edge.dest_hub_id] = (
                    u,
                    HubHopPlan(
                        origin_hub_id=u,
                        dest_hub_id=edge.dest_hub_id,
                        road_distance_km=round(float(edge.road_distance_km), 2),
                        estimated_duration_min=round(float(edge.estimated_duration_min), 1),
                        handling_delay_min=round(float(edge.handling_delay_min), 1),
                        transportation_cost_inr=round(float(edge.transportation_cost_inr), 2),
                        scheduled_departure_at=dep,
                        scheduled_arrival_at=arr,
                    ),
                )
                heapq.heappush(pq, (cand_metric, edge.dest_hub_id))

    if dest_hub_id not in parent_hop:
        raise ValueError(f"No feasible active hub corridor from hub {origin_hub_id} to hub {dest_hub_id}.")

    hops: List[HubHopPlan] = []
    cur_id: Optional[int] = dest_hub_id
    while cur_id is not None:
        link = parent_hop[cur_id]
        if link is None:
            break
        prev_id, hop = link
        hops.append(hop)
        cur_id = prev_id
    hops.reverse()

    hop_hub_ids = [origin_hub_id] + [h.dest_hub_id for h in hops]
    model_type = "DIRECT_HUB_TO_HUB" if len(hops) == 1 else "MULTI_HOP_REGIONAL"
    total_dur = max(0.0, (arrival_at[dest_hub_id] - start_ts).total_seconds() / 60.0)
    return ScheduledHubPathResult(
        model_type=model_type,
        hop_hub_ids=hop_hub_ids,
        hops=hops,
        total_distance_km=round(dist_map[dest_hub_id], 2),
        total_duration_min=round(total_dur, 1),
        total_cost_inr=round(cost_map[dest_hub_id], 2),
        estimated_arrival_at=arrival_at[dest_hub_id],
        edges_explored=explored,
    )


@dataclass(frozen=True)
class VolumetricParcelItem:
    parcel_id: int
    tracking_number: str
    weight_kg: float
    volume_cbm: float
    next_hub_id: Optional[int]
    final_dest_hub_id: Optional[int]
    priority: str = "NORMAL"
    deadline_epoch: float = 0.0


@dataclass(frozen=True)
class VolumetricVehicleSpec:
    vehicle_id: int
    vehicle_number: str
    vehicle_type: VehicleType
    max_weight_kg: float
    max_volume_cbm: float


@dataclass
class VolumetricBatchPlan:
    batch_key: str
    next_hub_id: Optional[int]
    final_dest_hub_id: Optional[int]
    parcel_ids: List[int] = field(default_factory=list)
    total_weight_kg: float = 0.0
    total_volume_cbm: float = 0.0
    weight_limit_kg: float = 0.0
    volume_limit_cbm: float = 0.0
    utilization_pct: float = 0.0
    priority: str = "NORMAL"


def pack_volumetric_ffd(
    parcels: Sequence[VolumetricParcelItem],
    max_weight_kg: float = 1000.0,
    max_volume_cbm: float = 8.0,
) -> Tuple[List[VolumetricBatchPlan], List[UnassignedParcelReason]]:
    """
    First-Fit Decreasing consolidation honoring both weight (kg) and volumetric (cbm) ceilings,
    grouped by next_hub_id and ranked by urgency and utilization impact.
    """
    priority_rank = {"URGENT": 0, "EXPRESS": 1, "HEAVY": 2, "NORMAL": 3}
    sorted_items = sorted(
        parcels,
        key=lambda p: (
            p.next_hub_id or 0,
            priority_rank.get(p.priority.upper(), 3),
            p.deadline_epoch or math.inf,
            -max(p.weight_kg / max(1.0, max_weight_kg), p.volume_cbm / max(0.01, max_volume_cbm)),
        ),
    )

    batches_by_hub: Dict[Optional[int], List[VolumetricBatchPlan]] = {}
    unassigned: List[UnassignedParcelReason] = []

    for item in sorted_items:
        w = max(0.0, float(item.weight_kg))
        v = max(0.0, float(item.volume_cbm))
        if w > max_weight_kg or v > max_volume_cbm:
            unassigned.append(
                UnassignedParcelReason(
                    parcel_id=item.parcel_id,
                    tracking_number=item.tracking_number,
                    reason_code="EXCEEDS_MAX_BATCH_ENVELOPE",
                    explanation=(
                        f"Parcel {item.tracking_number} ({w:.1f}kg, {v:.3f}cbm) exceeds batch envelope "
                        f"({max_weight_kg:.1f}kg, {max_volume_cbm:.2f}cbm)."
                    ),
                )
            )
            continue

        hub_batches = batches_by_hub.setdefault(item.next_hub_id, [])
        placed = False
        for batch in hub_batches:
            if (batch.total_weight_kg + w <= max_weight_kg) and (batch.total_volume_cbm + v <= max_volume_cbm):
                batch.parcel_ids.append(item.parcel_id)
                batch.total_weight_kg = round(batch.total_weight_kg + w, 2)
                batch.total_volume_cbm = round(batch.total_volume_cbm + v, 4)
                w_pct = (batch.total_weight_kg / max(1.0, max_weight_kg)) * 100.0
                v_pct = (batch.total_volume_cbm / max(0.01, max_volume_cbm)) * 100.0
                batch.utilization_pct = round(max(w_pct, v_pct), 1)
                if priority_rank.get(item.priority.upper(), 3) < priority_rank.get(batch.priority.upper(), 3):
                    batch.priority = item.priority.upper()
                placed = True
                break

        if not placed:
            idx = len(hub_batches) + 1
            w_pct = (w / max(1.0, max_weight_kg)) * 100.0
            v_pct = (v / max(0.01, max_volume_cbm)) * 100.0
            hub_batches.append(
                VolumetricBatchPlan(
                    batch_key=f"HUB{item.next_hub_id or 0}-B{idx}",
                    next_hub_id=item.next_hub_id,
                    final_dest_hub_id=item.final_dest_hub_id,
                    parcel_ids=[item.parcel_id],
                    total_weight_kg=round(w, 2),
                    total_volume_cbm=round(v, 4),
                    weight_limit_kg=float(max_weight_kg),
                    volume_limit_cbm=float(max_volume_cbm),
                    utilization_pct=round(max(w_pct, v_pct), 1),
                    priority=item.priority.upper(),
                )
            )

    all_batches = [b for hub_list in batches_by_hub.values() for b in hub_list]
    return all_batches, unassigned


def select_best_fit_vehicle(
    vehicles: Sequence[VolumetricVehicleSpec],
    required_weight_kg: float,
    required_volume_cbm: float,
) -> Optional[VolumetricVehicleSpec]:
    """Select the smallest available vehicle that safely carries both batch weight and volume."""
    candidates = [
        v
        for v in vehicles
        if v.max_weight_kg >= required_weight_kg and v.max_volume_cbm >= required_volume_cbm
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda v: (v.max_weight_kg, v.max_volume_cbm, v.vehicle_id))
