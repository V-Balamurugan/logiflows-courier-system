"""Phase 19 Hybrid Cloud Performance Benchmark (150 / 1,000 / 10,000 / 25,000 isolated workloads + Neon PostgreSQL probe)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import statistics
import sys
import time
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.database.session import Base
from app.models.branch import Branch
from app.models.enums import ParcelStatus, PaymentStatus, ServiceType, RouteObjective
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.outbox_service import OutboxService
from app.services.platform_worker import PlatformWorker
from app.services.routing.base import Waypoint
from app.services.routing.local import LocalHaversineOptimizer
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _pcts(samples_ms: list[float]) -> dict:
    s = sorted(samples_ms)
    n = len(s)
    return {
        "iterations": n,
        "p50_ms": round(statistics.median(s), 3),
        "p95_ms": round(s[min(n - 1, int(0.95 * n))], 3),
        "p99_ms": round(s[min(n - 1, int(0.99 * n))], 3),
    }


def _bulk_insert_parcels(db, target_total: int, *, district_name: str, lat: float, lng: float, prefix: str) -> None:
    current = db.query(Parcel.id).count()
    needed = target_total - current
    if needed <= 0:
        return
    org = db.query(Organization).first()
    branches = db.query(Branch).filter(Branch.organization_id == org.id).limit(2).all()
    ob_id, db_id = branches[0].id, branches[-1].id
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
                "current_owner_organization_id": org.id,
                "sender_name": f"Sender {seq}",
                "sender_phone": "+919000000001",
                "sender_address": f"{seq} Main Road, {district_name}",
                "sender_city": district_name,
                "sender_district": district_name,
                "sender_state": "Tamil Nadu",
                "sender_pincode": "626123",
                "origin_latitude": lat,
                "origin_longitude": lng,
                "receiver_name": f"Receiver {seq}",
                "receiver_phone": "+919000000002",
                "receiver_address": f"{seq} Bazaar St, {district_name}",
                "receiver_city": district_name,
                "receiver_district": district_name,
                "receiver_state": "Tamil Nadu",
                "receiver_pincode": "626117",
                "dest_latitude": 9.4515,
                "dest_longitude": 77.5535,
                "weight_kg": 2.0,
                "length_cm": 20.0,
                "width_cm": 15.0,
                "height_cm": 10.0,
                "volumetric_weight_kg": 0.6,
                "service_type": ServiceType.STANDARD.value,
                "delivery_status": ParcelStatus.BOOKED.value,
                "payment_status": PaymentStatus.PAID.value,
                "base_charge": 50.0,
                "weight_charge": 36.0,
                "service_charge": 0.0,
                "tax_amount": 15.48,
                "total_charge": 101.48,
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


def _bench_tier(db, label: str, target_count: int) -> dict:
    district = "VIRUDHUNAGAR" if target_count <= 10000 else "MADURAI"
    lat, lng = (9.4533, 77.7980) if district == "VIRUDHUNAGAR" else (9.9252, 78.1198)
    _bulk_insert_parcels(db, target_count, district_name=district, lat=lat, lng=lng, prefix=f"BM{target_count}")

    query_ms = []
    for _ in range(30):
        t0 = time.perf_counter()
        db.execute(
            text(
                "SELECT id, tracking_number, delivery_status FROM parcels "
                "WHERE sender_district = :d ORDER BY created_at DESC LIMIT 25"
            ),
            {"d": "VIRUDHUNAGAR"},
        ).fetchall()
        query_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "tier": label,
        "total_parcels": db.query(Parcel.id).count(),
        "indexed_district_query_25_rows": _pcts(query_ms),
    }


def main() -> None:
    db_path = Path("benchmark_phase19_tmp.db")
    if db_path.exists():
        db_path.unlink()

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        VirudhunagarPrototypeSeeder.seed(
            db, profile="virudhunagar_prototype", parcel_count=150, customer_count=20, train_ml=False
        )
        tiers = [
            _bench_tier(db, "150_prototype", 150),
            _bench_tier(db, "1000_district_pilot", 1000),
            _bench_tier(db, "10000_district_scale", 10000),
            _bench_tier(db, "25000_multi_district", 25000),
        ]

        # Local route optimization timing (8 stops in Virudhunagar corridor)
        depot = (9.5872, 77.9514)
        stops = [
            Waypoint(index=i, label=f"Stop {i + 1}", latitude=9.45 + i * 0.015, longitude=77.55 + i * 0.04)
            for i in range(8)
        ]
        route_ms = []
        for _ in range(25):
            t0 = time.perf_counter()
            LocalHaversineOptimizer.compute_route(start=depot, waypoints=stops, objective="FASTEST")
            route_ms.append((time.perf_counter() - t0) * 1000.0)

        # Outbox + PlatformWorker sweep latency
        org = db.query(Organization).first()
        worker_ms = []
        for i in range(10):
            OutboxService.enqueue(
                db,
                event_type="PARCEL_BOOKED",
                aggregate_type="PARCEL",
                aggregate_id=str(i + 1),
                organization_id=org.id,
                idempotency_key=f"bm19-ob-{uuid.uuid4().hex}",
                payload={"sample": i},
            )
            db.commit()
            t0 = time.perf_counter()
            PlatformWorker.run_once(db, worker_id="bench-worker-1", max_jobs=10, include_dispatch=False, include_ml=False)
            worker_ms.append((time.perf_counter() - t0) * 1000.0)

        # Optional live Neon PostgreSQL latency measurement when DATABASE_URL is postgres
        neon_probe = {"executed": False}
        if not settings.DATABASE_URL.startswith("sqlite"):
            from app.database.session import engine as live_engine

            sql_ms = []
            with live_engine.connect() as conn:
                for _ in range(8):
                    t0 = time.perf_counter()
                    conn.execute(
                        text(
                            "SELECT id, tracking_number FROM parcels WHERE sender_district = 'VIRUDHUNAGAR' ORDER BY created_at DESC LIMIT 25"
                        )
                    ).fetchall()
                    sql_ms.append((time.perf_counter() - t0) * 1000.0)
            neon_probe = {
                "executed": True,
                "note": "Remote measurement from local Windows host (India) to Neon us-east-2 over TLS",
                "pool_mode": settings.DB_POOL_MODE,
                "indexed_parcel_query_25_rows": _pcts(sql_ms),
            }

        out = {
            "sqlite_isolated_scale_tiers": tiers,
            "local_route_optimization_8_stops": _pcts(route_ms),
            "platform_worker_outbox_sweep": _pcts(worker_ms),
            "live_neon_postgresql_probe": neon_probe,
        }
        print(json.dumps(out, indent=2))
    finally:
        db.close()
        engine.dispose()
        if db_path.exists():
            db_path.unlink()


if __name__ == "__main__":
    main()
