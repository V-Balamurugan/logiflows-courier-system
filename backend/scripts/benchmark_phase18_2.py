"""Phase 18.2 Performance & Scalability Benchmark across Profiles A (Prototype 150), B (District 10,000), and C (Multi-District 25,000)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import statistics
import sys
import time

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.session import Base
from app.models.branch import Branch
from app.models.enums import ParcelStatus, PaymentStatus, ServiceType, UserRole
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.services.geography_service import point_in_district_boundary
from app.services.regional_service import RegionalActivationService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _measure_percentiles(fn, iterations: int = 50) -> dict:
    timings_ms = []
    for i in range(iterations):
        t0 = time.perf_counter()
        fn(i)
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    timings_ms.sort()
    p50 = statistics.median(timings_ms)
    p95 = timings_ms[min(len(timings_ms) - 1, int(0.95 * len(timings_ms)))]
    p99 = timings_ms[min(len(timings_ms) - 1, int(0.99 * len(timings_ms)))]
    return {
        "iterations": iterations,
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
        "p99_ms": round(p99, 3),
        "max_ms": round(max(timings_ms), 3),
    }


def _bulk_insert_parcels(db, target_total: int, *, district_name: str, lat: float, lng: float, prefix: str) -> None:
    current = db.query(Parcel.id).count()
    needed = target_total - current
    if needed <= 0:
        return

    org = db.query(Organization).first()
    branches = db.query(Branch).filter(Branch.organization_id == org.id).limit(2).all()
    ob_id = branches[0].id
    db_id = branches[-1].id
    now = datetime.now(timezone.utc)

    batch = []
    for idx in range(needed):
        seq = current + idx + 1
        batch.append(
            {
                "tracking_number": f"{prefix}-{seq:07d}",
                "customer_id": None,
                "origin_branch_id": ob_id,
                "dest_branch_id": db_id,
                "booking_organization_id": org.id,
                "sender_name": f"Sender {seq}",
                "sender_phone": "+919000000001",
                "sender_address": f"{seq} Main Road, {district_name}",
                "sender_city": district_name,
                "sender_district": district_name,
                "sender_state": "Tamil Nadu",
                "sender_pincode": "626001",
                "origin_latitude": lat,
                "origin_longitude": lng,
                "receiver_name": f"Receiver {seq}",
                "receiver_phone": "+919000000002",
                "receiver_address": f"{seq} Bazaar Street, {district_name}",
                "receiver_city": district_name,
                "receiver_district": district_name,
                "receiver_state": "Tamil Nadu",
                "receiver_pincode": "626203",
                "dest_latitude": 9.351634,
                "dest_longitude": 77.921129,
                "weight_kg": 1.5,
                "length_cm": 20.0,
                "width_cm": 15.0,
                "height_cm": 10.0,
                "volumetric_weight_kg": 0.6,
                "chargeable_weight_kg": 1.5,
                "service_type": ServiceType.STANDARD.value,
                "delivery_status": ParcelStatus.BOOKED.value,
                "payment_status": PaymentStatus.PAID.value,
                "base_charge": 50.0,
                "weight_charge": 37.5,
                "service_charge": 0.0,
                "tax_amount": 15.75,
                "total_charge": 103.25,
                "qr_code_data": f"QR-{prefix}-{seq:07d}",
                "is_demo": True,
                "created_at": now - timedelta(minutes=(seq % 500)),
                "updated_at": now,
            }
        )
        if len(batch) >= 2000:
            db.bulk_insert_mappings(Parcel, batch)
            db.commit()
            batch.clear()
    if batch:
        db.bulk_insert_mappings(Parcel, batch)
        db.commit()


def run_benchmark() -> dict:
    db_path = Path("benchmark_phase18_2_tmp.db")
    if db_path.exists():
        db_path.unlink()

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        inside_pts = [
            (9.58224, 77.95370),
            (9.45083, 77.79767),
            (9.35163, 77.92113),
            (9.50732, 78.09590),
        ]
        outside_pts = [
            (9.92520, 78.11980),
            (8.71390, 77.75670),
        ]

        # Profile A — Virudhunagar Prototype Scale (~150 parcels, 1 district)
        t_seed = time.perf_counter()
        proto = VirudhunagarPrototypeSeeder.seed(
            db, profile="virudhunagar_prototype", parcel_count=150, customer_count=50, train_ml=False
        )
        profile_a_seed_s = round(time.perf_counter() - t_seed, 3)

        pip_bench = _measure_percentiles(
            lambda i: point_in_district_boundary(
                *(inside_pts[i % len(inside_pts)] if i % 2 == 0 else outside_pts[i % len(outside_pts)]),
                "VIRUDHUNAGAR",
                db=None,
            ),
            iterations=200,
        )
        profile_a_query = _measure_percentiles(
            lambda _: db.query(Parcel)
            .filter(Parcel.sender_district == "Virudhunagar")
            .order_by(Parcel.created_at.desc())
            .limit(25)
            .all(),
            iterations=50,
        )
        profile_a_overview = _measure_percentiles(
            lambda _: RegionalActivationService.get_regions_overview(db),
            iterations=30,
        )
        profile_a_routes = _measure_percentiles(
            lambda _: compute_alternative_road_routes(
                9.45083, 77.79767, 9.35163, 77.92113, provider="local", max_alternatives=3, db=db
            ),
            iterations=20,
        )

        # Profile B — Virudhunagar District Growth Scale (10,000 parcels)
        t_b = time.perf_counter()
        _bulk_insert_parcels(
            db,
            10000,
            district_name="Virudhunagar",
            lat=9.58224,
            lng=77.95370,
            prefix="LF-BENCH-VNR",
        )
        profile_b_seed_s = round(time.perf_counter() - t_b, 3)
        profile_b_count = db.query(Parcel.id).count()
        profile_b_query = _measure_percentiles(
            lambda i: db.query(Parcel)
            .filter(Parcel.sender_district == "Virudhunagar", Parcel.delivery_status == ParcelStatus.BOOKED)
            .order_by(Parcel.created_at.desc())
            .offset((i % 10) * 25)
            .limit(25)
            .all(),
            iterations=50,
        )

        # Profile C — Multi-District Expansion Scale (25,000 parcels, Virudhunagar + Madurai active)
        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        RegionalActivationService.activate_district(db, "MADURAI", actor=admin)
        t_c = time.perf_counter()
        _bulk_insert_parcels(
            db,
            25000,
            district_name="Madurai",
            lat=9.92520,
            lng=78.11980,
            prefix="LF-BENCH-MDU",
        )
        profile_c_seed_s = round(time.perf_counter() - t_c, 3)
        profile_c_count = db.query(Parcel.id).count()
        profile_c_query = _measure_percentiles(
            lambda i: db.query(Parcel)
            .filter(Parcel.sender_district == ("Virudhunagar" if i % 2 == 0 else "Madurai"))
            .order_by(Parcel.created_at.desc())
            .limit(25)
            .all(),
            iterations=50,
        )
        profile_c_serviceability = _measure_percentiles(
            lambda i: RegionalActivationService.validate_point_serviceable(
                db, *(inside_pts[0] if i % 2 == 0 else (9.92520, 78.11980)), role_label="MultiCheck"
            ),
            iterations=100,
        )
        query_plan_rows = [
            str(r)
            for r in db.execute(
                text(
                    "EXPLAIN QUERY PLAN SELECT id, tracking_number FROM parcels "
                    "WHERE sender_district = 'Virudhunagar' ORDER BY created_at DESC LIMIT 25"
                )
            ).fetchall()
        ]

        report = {
            "polygon_pip_2185_vertices": pip_bench,
            "profile_a_virudhunagar_prototype": {
                "seed_seconds": profile_a_seed_s,
                "parcel_count": proto["totals"]["parcels"],
                "paginated_query": profile_a_query,
                "regions_overview": profile_a_overview,
                "route_alternatives": profile_a_routes,
            },
            "profile_b_district_scale_10k": {
                "insert_seconds": profile_b_seed_s,
                "parcel_count": profile_b_count,
                "paginated_query": profile_b_query,
            },
            "profile_c_multi_district_scale_25k": {
                "insert_seconds": profile_c_seed_s,
                "parcel_count": profile_c_count,
                "active_districts": RegionalActivationService.get_effective_policy(db)["active_districts"],
                "paginated_query": profile_c_query,
                "serviceability_check": profile_c_serviceability,
                "sqlite_query_plan": query_plan_rows,
            },
        }
        out_dir = Path(__file__).resolve().parents[2] / "artifacts"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "phase18_2_benchmark.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return report
    finally:
        db.close()
        engine.dispose()
        if db_path.exists():
            db_path.unlink()


if __name__ == "__main__":
    run_benchmark()
