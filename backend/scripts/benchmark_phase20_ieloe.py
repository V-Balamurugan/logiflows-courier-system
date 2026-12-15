"""Phase 20 IELOE Algorithm Complexity & Empirical Benchmark Suite."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import random
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.enums import VehicleType
from app.services.gpfd.scoring import evaluate_route_insertion_detour, score_candidates_gpfd
from app.services.routing.graph_solvers import (
    CorridorNode,
    HubGraphEdge,
    VolumetricParcelItem,
    astar_shortest_path,
    build_tamil_nadu_corridor_graph,
    dijkstra_shortest_path,
    earliest_arrival_hub_route,
    pack_volumetric_ffd,
    yens_k_shortest_paths,
)


def main() -> None:
    rng = random.Random(2026)

    # 1. Hub Graph Path Solvers Benchmark (Virudhunagar 8 hubs + TN 32-node stress graph)
    nodes_8 = [
        CorridorNode(f"H{i}", f"Hub-{i}", 9.35 + (i % 4) * 0.09, 77.55 + (i // 2) * 0.14)
        for i in range(8)
    ]
    nm8, adj8 = build_tamil_nadu_corridor_graph(nodes_8, k_nearest=4, vehicle_type=VehicleType.TRUCK)
    nodes_32 = [
        CorridorNode(f"N{i}", f"Node-{i}", 9.40 + (i % 8) * 0.08, 77.70 + (i // 8) * 0.14)
        for i in range(32)
    ]
    nm32, adj32 = build_tamil_nadu_corridor_graph(nodes_32, k_nearest=4, vehicle_type=VehicleType.TRUCK)

    hub_edges = [
        HubGraphEdge(
            origin_hub_id=i,
            dest_hub_id=j,
            road_distance_km=20.0 + ((i + j) % 7) * 5.0,
            estimated_duration_min=30.0 + ((i + j) % 7) * 7.0,
            transportation_cost_inr=250.0 + (i + j) * 20.0,
            departure_times=("07:30", "11:30", "15:30", "19:30"),
        )
        for i in range(1, 9)
        for j in range(1, 9)
        if i != j and abs(i - j) <= 3
    ]
    ready_at = datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc)

    # 2. Volumetric FFD packing at 100 and 500 parcels vs unbatched naive per-parcel dispatch
    parcels_100 = [
        VolumetricParcelItem(
            parcel_id=i,
            tracking_number=f"LF-BENCH-{i:04d}",
            weight_kg=round(rng.uniform(2.0, 65.0), 1),
            volume_cbm=round(rng.uniform(0.01, 0.45), 3),
            next_hub_id=(i % 4) + 1,
            final_dest_hub_id=(i % 4) + 1,
            priority=rng.choice(["NORMAL", "NORMAL", "EXPRESS", "URGENT"]),
            deadline_epoch=ready_at.timestamp() + rng.uniform(3600, 86400),
        )
        for i in range(100)
    ]
    parcels_500 = [
        VolumetricParcelItem(
            parcel_id=i,
            tracking_number=f"LF-BENCH-{i:04d}",
            weight_kg=round(rng.uniform(2.0, 65.0), 1),
            volume_cbm=round(rng.uniform(0.01, 0.45), 3),
            next_hub_id=(i % 7) + 1,
            final_dest_hub_id=(i % 7) + 1,
            priority=rng.choice(["NORMAL", "NORMAL", "EXPRESS", "URGENT"]),
            deadline_epoch=ready_at.timestamp() + rng.uniform(3600, 86400),
        )
        for i in range(500)
    ]

    # 3. GPFD Scoring + Level-1 Detour Insertion over 20 agents
    cands = [
        {
            "agent_user_id": i + 1,
            "agent_name": f"Agent {i+1}",
            "pickup_eta_seconds": rng.uniform(120, 1400),
            "active_assignments": rng.randint(0, 2),
            "idle_seconds": rng.uniform(60, 3000),
            "recent_available_seconds": rng.uniform(3600, 28800),
            "recent_confirmed_assignments": rng.randint(0, 8),
        }
        for i in range(20)
    ]
    stops = [(9.58 + i * 0.01, 77.95 - i * 0.01) for i in range(8)]

    def _bench_ms(fn, iters: int = 50):
        t0 = time.perf_counter()
        out = None
        for _ in range(iters):
            out = fn()
        return ((time.perf_counter() - t0) * 1000.0) / iters, out

    t_dijk_8, r_dijk_8 = _bench_ms(lambda: dijkstra_shortest_path(nm8, adj8, "H0", "H7"), 100)
    t_astar_8, r_astar_8 = _bench_ms(lambda: astar_shortest_path(nm8, adj8, "H0", "H7"), 100)
    t_yens_8, r_yens_8 = _bench_ms(lambda: yens_k_shortest_paths(nm8, adj8, "H0", "H7", k=3), 50)
    t_dijk_32, r_dijk_32 = _bench_ms(lambda: dijkstra_shortest_path(nm32, adj32, "N0", "N31"), 50)
    t_astar_32, r_astar_32 = _bench_ms(lambda: astar_shortest_path(nm32, adj32, "N0", "N31"), 50)
    t_sched, r_sched = _bench_ms(
        lambda: earliest_arrival_hub_route(hub_edges, 1, 8, ready_at=ready_at), 100
    )
    t_ffd_100, (b100, _) = _bench_ms(lambda: pack_volumetric_ffd(parcels_100, 1000.0, 8.0), 50)
    t_ffd_500, (b500, _) = _bench_ms(lambda: pack_volumetric_ffd(parcels_500, 1000.0, 8.0), 20)
    t_gpfd, _ = _bench_ms(lambda: score_candidates_gpfd(cands, dispatch_request_id=101), 100)
    t_detour, _ = _bench_ms(lambda: evaluate_route_insertion_detour(stops, 9.61, 77.91), 200)

    avg_util_100 = round(sum(b.utilization_pct for b in b100) / max(1, len(b100)), 1)
    avg_util_500 = round(sum(b.utilization_pct for b in b500) / max(1, len(b500)), 1)

    print("BENCHMARK_ROW|Dijkstra (8 hubs)|", f"{t_dijk_8:.3f} ms|explored={r_dijk_8.edges_explored}|path={r_dijk_8.path_ids}")
    print("BENCHMARK_ROW|A* Geodesic (8 hubs)|", f"{t_astar_8:.3f} ms|explored={r_astar_8.edges_explored}|path={r_astar_8.path_ids}")
    print("BENCHMARK_ROW|Yen K=3 Shortest (8 hubs)|", f"{t_yens_8:.3f} ms|paths={len(r_yens_8)}|best_km={r_yens_8[0].total_distance_km}")
    print("BENCHMARK_ROW|Dijkstra (32 nodes)|", f"{t_dijk_32:.3f} ms|explored={r_dijk_32.edges_explored}")
    print("BENCHMARK_ROW|A* Geodesic (32 nodes)|", f"{t_astar_32:.3f} ms|explored={r_astar_32.edges_explored}")
    print("BENCHMARK_ROW|Schedule-Aware Earliest Arrival (8 hubs)|", f"{t_sched:.3f} ms|model={r_sched.model_type}|hops={len(r_sched.hops)}|km={r_sched.total_distance_km}")
    print("BENCHMARK_ROW|Volumetric FFD Consolidation (100 parcels)|", f"{t_ffd_100:.3f} ms|batches={len(b100)}|avg_util={avg_util_100}%|trips_saved={100 - len(b100)}")
    print("BENCHMARK_ROW|Volumetric FFD Consolidation (500 parcels)|", f"{t_ffd_500:.3f} ms|batches={len(b500)}|avg_util={avg_util_500}%|trips_saved={500 - len(b500)}")
    print("BENCHMARK_ROW|GPFD Multi-Criteria Score (20 agents)|", f"{t_gpfd:.3f} ms")
    print("BENCHMARK_ROW|Level-1 Greedy Detour Insertion (8 stops)|", f"{t_detour:.3f} ms")


if __name__ == "__main__":
    main()
