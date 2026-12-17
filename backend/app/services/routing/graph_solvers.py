"""Weighted graph shortest-path solvers (Dijkstra, A*) and multi-vehicle capacitated dispatch planner."""
from dataclasses import dataclass, field
import heapq
import math
from typing import Dict, List, Optional, Sequence, Tuple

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
