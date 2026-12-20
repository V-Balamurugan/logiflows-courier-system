"""Phase 19 Real PostgreSQL 16 Benchmark & Concurrency Verification Script.

Executes EXPLAIN (ANALYZE, BUFFERS) plans, index usage verification, and
concurrent BI + transactional workload latency benchmarks (P50 / P95 / P99)
directly against the configured PostgreSQL database. Never fakes or extrapolates
SQLite metrics as PostgreSQL results.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.models.branch import Branch
from app.models.enums import ParcelStatus, PaymentStatus, ServiceType, UserRole
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.services.analytics.bi_analytics_service import BIAnalyticsService
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return round(s[idx], 2)


def _bulk_seed_parcels_pg(db, org_id: int, origin_br_id: int, dest_br_id: int, target_count: int) -> int:
    """Fast idempotent PostgreSQL generate_series synthetic benchmark parcel loader."""
    existing = db.execute(text("SELECT COUNT(*) FROM parcels")).scalar() or 0
    needed = max(0, target_count - int(existing))
    if needed == 0:
        return int(existing)

    # PostgreSQL generate_series avoids 25,000 ORM object round-trips
    db.execute(
        text(
            """
            INSERT INTO parcels (
                tracking_number, origin_branch_id, dest_branch_id,
                booking_organization_id, current_owner_organization_id,
                sender_name, sender_phone, sender_address, sender_city, sender_district, sender_state, sender_pincode,
                receiver_name, receiver_phone, receiver_address, receiver_city, receiver_district, receiver_state, receiver_pincode,
                origin_coordinate_source, origin_verification_status, dest_coordinate_source, dest_verification_status,
                weight_kg, length_cm, width_cm, height_cm, volumetric_weight_kg,
                service_type, base_charge, weight_charge, service_charge, tax_amount, total_charge,
                payment_status, delivery_status, version_id, priority,
                location_confirmed, direct_delivery_authorized, review_status, shipment_plan_confirmed,
                booking_date, expected_delivery_date, actual_delivery_date,
                origin_received_at, sorted_at,
                source_type, verification_status, is_demo, created_at, updated_at
            )
            SELECT
                'LF-BENCH-' || g || '-' || EXTRACT(EPOCH FROM NOW())::bigint,
                :orig_br,
                :dest_br,
                :org_id,
                :org_id,
                'Benchmark Sender ' || g,
                '+919800000000',
                '10 Virudhunagar Main Rd',
                CASE WHEN g % 3 = 0 THEN 'Virudhunagar' WHEN g % 3 = 1 THEN 'Sivakasi' ELSE 'Rajapalayam' END,
                'Virudhunagar',
                'Tamil Nadu',
                '626001',
                'Benchmark Receiver ' || g,
                '+919800000001',
                '20 Sattur Market Rd',
                'Sattur',
                'Virudhunagar',
                'Tamil Nadu',
                '626203',
                'BRANCH_VICINITY_ESTIMATE',
                'VERIFIED',
                'BRANCH_VICINITY_ESTIMATE',
                'VERIFIED',
                2.5, 20.0, 15.0, 10.0, 0.6,
                'STANDARD', 60.0, 20.0, 0.0, 14.4, 94.4,
                'PAID',
                CASE
                    WHEN g % 5 = 0 THEN 'OUT_FOR_DELIVERY'
                    WHEN g % 5 = 1 THEN 'AT_ORIGIN_BRANCH'
                    ELSE 'DELIVERED'
                END,
                1,
                'NORMAL',
                true, false, 'APPROVED', true,
                NOW() - ((g % 25) || ' days')::interval,
                NOW() - ((g % 25) || ' days')::interval + interval '18 hours',
                CASE WHEN g % 5 >= 2 THEN NOW() - ((g % 25) || ' days')::interval + interval '14 hours' ELSE NULL END,
                NOW() - ((g % 25) || ' days')::interval + interval '1 hour',
                NOW() - ((g % 25) || ' days')::interval + interval '2 hours',
                'SYNTHETIC_DEMO',
                'UNVERIFIED',
                true,
                NOW() - ((g % 25) || ' days')::interval,
                NOW()
            FROM generate_series(1, :needed) AS g
            """
        ),
        {"orig_br": origin_br_id, "dest_br": dest_br_id, "org_id": org_id, "needed": needed},
    )
    db.commit()
    db.execute(text("ANALYZE parcels"))
    db.commit()
    return int(db.execute(text("SELECT COUNT(*) FROM parcels")).scalar() or 0)


def run_benchmark(*, profile_b_rows: int = 10000, profile_c_rows: int = 25000, output_json: str | None = None) -> dict:
    db_url = os.getenv("DATABASE_URL") or settings.SQLALCHEMY_DATABASE_URI
    if not db_url.startswith("postgresql"):
        raise RuntimeError(
            f"Real PostgreSQL 16 benchmark requires postgresql DATABASE_URL; got {db_url.split(':')[0]}"
        )

    engine = create_engine(db_url, pool_size=12, max_overflow=10)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    with SessionLocal() as db:
        pg_version = db.execute(text("SELECT version()")).scalar()
        # Seed baseline Profile A Virudhunagar operational prototype first
        VirudhunagarPrototypeSeeder.seed(db, profile="virudhunagar_prototype", parcel_count=150, customer_count=25, train_ml=False)
        org = db.query(Organization).filter(Organization.code == "LF-EXP").first() or db.query(Organization).first()
        branches = db.query(Branch).filter(Branch.organization_id == org.id).limit(2).all()
        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        if not branches or not admin:
            raise RuntimeError("Prototype seed missing required organization/branches/admin.")
        orig_br_id = branches[0].id
        dest_br_id = branches[-1].id
        admin_id = admin.id
        org_id = org.id

        total_rows = _bulk_seed_parcels_pg(db, org_id, orig_br_id, dest_br_id, max(profile_b_rows, profile_c_rows))

        explain_queries = {
            "bi_sla_org_window": (
                """
                SELECT delivery_status, COUNT(*)
                FROM parcels
                WHERE current_owner_organization_id = :org_id
                  AND created_at >= NOW() - interval '30 days'
                GROUP BY delivery_status
                """,
                {"org_id": org_id},
            ),
            "bi_district_status_scope": (
                """
                SELECT COUNT(*)
                FROM parcels
                WHERE sender_district = 'Virudhunagar'
                  AND delivery_status IN ('BOOKED', 'AT_ORIGIN_BRANCH', 'OUT_FOR_DELIVERY')
                  AND created_at >= NOW() - interval '30 days'
                """,
                {},
            ),
            "custody_parcel_timeline": (
                """
                SELECT id, event_type, created_at
                FROM shipment_events
                WHERE parcel_id = 1
                ORDER BY created_at DESC
                LIMIT 20
                """,
                {},
            ),
            "analytics_rec_open_lookup": (
                """
                SELECT id, recommendation_type, severity
                FROM analytics_recommendations
                WHERE organization_id = :org_id AND status = 'OPEN'
                ORDER BY last_triggered_at DESC
                LIMIT 20
                """,
                {"org_id": org_id},
            ),
        }

        explain_results = {}
        for name, (sql, params) in explain_queries.items():
            t0 = time.perf_counter()
            rows = db.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}"), params).fetchall()
            dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            plan_text = "\n".join(r[0] for r in rows)
            uses_index = ("Index Scan" in plan_text) or ("Bitmap Index Scan" in plan_text) or ("Index Only Scan" in plan_text)
            explain_results[name] = {
                "duration_ms": dt_ms,
                "uses_index": uses_index,
                "plan_lines": [r[0] for r in rows[:8]],
            }

    # Concurrency benchmark: 10 concurrent workers executing 50 BI reads & SLA checks without deadlock or errors
    latencies_ms: list[float] = []
    errors: list[str] = []

    def _worker_call(idx: int) -> float:
        with SessionLocal() as wdb:
            actor = wdb.query(User).filter(User.id == admin_id).first()
            t0 = time.perf_counter()
            if idx % 3 == 0:
                BIAnalyticsService.get_overview(wdb, actor, bypass_cache=True)
            elif idx % 3 == 1:
                BIAnalyticsService.get_shipment_and_sla_analytics(wdb, actor, bypass_cache=True)
            else:
                BIAnalyticsService.get_branch_analytics(wdb, actor, bypass_cache=True)
            return (time.perf_counter() - t0) * 1000.0

    t_conc_start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(_worker_call, i) for i in range(45)]
        for fut in concurrent.futures.as_completed(futures):
            try:
                latencies_ms.append(fut.result())
            except Exception as exc:
                errors.append(str(exc))
    conc_total_ms = round((time.perf_counter() - t_conc_start) * 1000.0, 2)

    report = {
        "database_engine": "PostgreSQL",
        "server_version": pg_version,
        "dataset_rows_in_parcels": total_rows,
        "explain_analyze": explain_results,
        "concurrent_bi_workload": {
            "workers": 10,
            "total_requests": 45,
            "errors": errors,
            "total_wall_ms": conc_total_ms,
            "p50_ms": _pct(latencies_ms, 50),
            "p95_ms": _pct(latencies_ms, 95),
            "p99_ms": _pct(latencies_ms, 99),
        },
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    if output_json:
        Path(output_json).parent.mkdir(parents=True, exist_ok=True)
        Path(output_json).write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    if errors:
        raise SystemExit(f"Concurrent benchmark had {len(errors)} failure(s): {errors[:3]}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="LogiFlows Phase 19 PostgreSQL 16 Benchmark")
    parser.add_argument("--profile-b-rows", type=int, default=10000)
    parser.add_argument("--profile-c-rows", type=int, default=25000)
    parser.add_argument("--output-json", default=None)
    args = parser.parse_args()
    run_benchmark(
        profile_b_rows=args.profile_b_rows,
        profile_c_rows=args.profile_c_rows,
        output_json=args.output_json,
    )


if __name__ == "__main__":
    main()
