"""Performance and scaling benchmarks across Prototype, District Growth, and Multi-District scales."""
from __future__ import annotations

import json
from pathlib import Path
import statistics
import sys
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base
from app.models.parcel import Parcel
from app.services.geography_service import point_in_district_boundary
from app.services.regional_service import RegionalActivationService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _measure_p95(fn, iterations: int = 50) -> dict:
    timings_ms = []
    for i in range(iterations):
        t0 = time.perf_counter()
        fn(i)
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    timings_ms.sort()
    p50 = statistics.median(timings_ms)
    p95 = timings_ms[min(len(timings_ms) - 1, int(0.95 * len(timings_ms)))]
    return {
        "iterations": iterations,
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "max_ms": round(max(timings_ms), 3),
    }


def run_benchmark() -> dict:
    db_path = Path("benchmark_phase18_1_tmp.db")
    if db_path.exists():
        db_path.unlink()

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        # 1. Geospatial Point-in-Polygon over 2,185-vertex Virudhunagar OSM Polygon
        inside_pts = [
            (9.58224, 77.95370),  # Virudhunagar
            (9.45083, 77.79767),  # Sivakasi
            (9.35163, 77.92113),  # Sattur
            (9.50732, 78.09590),  # Aruppukkottai
        ]
        outside_pts = [
            (9.92520, 78.11980),  # Madurai
            (8.71390, 77.75670),  # Tirunelveli
        ]
        pip_bench = _measure_p95(
            lambda i: point_in_district_boundary(
                *(inside_pts[i % len(inside_pts)] if i % 2 == 0 else outside_pts[i % len(outside_pts)]),
                "VIRUDHUNAGAR",
                db=None,
            ),
            iterations=200,
        )

        # 2. Scale 1: Prototype Scale (1 district, 150 parcels)
        t_seed1 = time.perf_counter()
        res_proto = VirudhunagarPrototypeSeeder.seed(
            db, profile="virudhunagar_prototype", parcel_count=150, customer_count=50, train_ml=False
        )
        seed1_s = round(time.perf_counter() - t_seed1, 3)

        svc_proto = _measure_p95(
            lambda i: RegionalActivationService.validate_point_serviceable(
                db, *inside_pts[i % len(inside_pts)], role_label="Pickup"
            ),
            iterations=100,
        )
        overview_proto = _measure_p95(lambda _: RegionalActivationService.get_regions_overview(db), iterations=30)
        route_proto = _measure_p95(
            lambda _: compute_alternative_road_routes(
                9.45083, 77.79767, 9.35163, 77.92113, provider="local", max_alternatives=3, db=db
            ),
            iterations=20,
        )

        # 3. Scale 2: Single District Higher Volume (1,200 parcels)
        VirudhunagarPrototypeSeeder.seed(
            db, profile="virudhunagar_prototype", parcel_count=1200, customer_count=50, train_ml=False
        )
        cnt_dist = db.query(Parcel.id).count()
        query_dist = _measure_p95(
            lambda _: db.query(Parcel).filter(Parcel.sender_district == "Virudhunagar").limit(25).all(),
            iterations=50,
        )

        # 4. Scale 3: Multi-District Expansion (Virudhunagar + Madurai active)
        from app.models.user import User
        from app.models.enums import UserRole

        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        RegionalActivationService.activate_district(db, "MADURAI", actor=admin)
        svc_multi = _measure_p95(
            lambda i: RegionalActivationService.validate_point_serviceable(
                db, *(inside_pts[0] if i % 2 == 0 else (9.92520, 78.11980)), role_label="MultiCheck"
            ),
            iterations=100,
        )

        report = {
            "polygon_pip_2185_vertices": pip_bench,
            "prototype_scale_150_parcels": {
                "seed_seconds": seed1_s,
                "totals": res_proto["totals"],
                "serviceability_check": svc_proto,
                "regions_overview": overview_proto,
                "intra_district_route_calc": route_proto,
            },
            "district_growth_scale": {
                "parcel_count": cnt_dist,
                "paginated_parcel_query": query_dist,
            },
            "multi_district_scale_2_districts": {
                "active_districts": RegionalActivationService.get_effective_policy(db)["active_districts"],
                "multi_district_serviceability_check": svc_multi,
            },
        }
        out_path = Path(__file__).resolve().parents[2] / "artifacts"
        out_path.mkdir(parents=True, exist_ok=True)
        file_out = out_path / "phase18_1_benchmark.json"
        file_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return report
    finally:
        db.close()
        engine.dispose()
        if db_path.exists():
            db_path.unlink()


if __name__ == "__main__":
    run_benchmark()
