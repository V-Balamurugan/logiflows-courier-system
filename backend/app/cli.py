"""Command line interface for LogiFlows operations and administration."""
import sys
import argparse
import time
from datetime import datetime, timezone, timedelta
from typing import List, Tuple
from sqlalchemy import text
from app.core.config import settings
from app.database.session import SessionLocal, engine
from app.database.init_db import init_db
from app.models.enums import RouteStatus, UserRole
from app.models.route import DeliveryRoute
from app.models.user import User
from app.schemas.route import DriverTelemetryInput
from app.services.route_service import RouteService


def simulate_drivers_command(max_routes: int = 5, steps_per_route: int = 5, delay: float = 0.2) -> int:
    """Simulate live driver telemetry along planned route polylines."""
    print(f"Starting driver telemetry simulation (max_routes={max_routes}, steps={steps_per_route}, delay={delay}s)...")
    db = SessionLocal()
    try:
        active_routes = (
            db.query(DeliveryRoute)
            .filter(DeliveryRoute.status.in_([RouteStatus.IN_PROGRESS, RouteStatus.DISPATCHED]))
            .limit(max_routes)
            .all()
        )

        if not active_routes:
            print("No DISPATCHED or IN_PROGRESS routes found to simulate. Please dispatch a route first via UI or API.")
            return 0

        # Create or fetch system user for CLI operations
        cli_user = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        if not cli_user:
            cli_user = User(
                email="system_cli@logiflows.in",
                hashed_password="cli",
                full_name="CLI Simulator Admin",
                role=UserRole.SUPER_ADMIN,
                is_active=True,
            )

        simulated_count = 0
        for route in active_routes:
            if route.status == RouteStatus.DISPATCHED:
                print(f"Starting dispatched route #{route.id} ({route.route_code})...")
                RouteService.start_route(db, cli_user, route.id)

            # Gather route points from geometry or stops
            points: List[Tuple[float, float]] = []
            if route.route_geometry:
                parsed_pts = RouteService._parse_geometry(route.route_geometry)
                if parsed_pts:
                    points = [(pt[0], pt[1]) for pt in parsed_pts]

            if not points:
                if route.branch and route.branch.latitude:
                    points.append((float(route.branch.latitude), float(route.branch.longitude)))
                for s in sorted(route.stops, key=lambda x: x.sequence_order):
                    if s.latitude and s.longitude:
                        points.append((float(s.latitude), float(s.longitude)))

            if len(points) < 2:
                print(f"Route {route.route_code} has insufficient waypoints ({len(points)}). Skipping.")
                continue

            print(f"Simulating Route {route.route_code} (Driver: {route.driver_name or 'Agent'}, Stops: {len(route.stops)})...")

            # Interpolate steps along path
            slice_step = max(1, len(points) // steps_per_route)
            sample_points = points[::slice_step][:steps_per_route]

            for idx, pt in enumerate(sample_points):
                now_ts = datetime.now(timezone.utc)
                inp = DriverTelemetryInput(
                    latitude=pt[0],
                    longitude=pt[1],
                    speed_kmh=36.5,
                    heading_deg=90.0,
                    accuracy_m=5.0,
                    timestamp=now_ts,
                )
                res = RouteService.ingest_driver_telemetry(db, cli_user, route.id, inp)
                print(
                    f"  [{route.route_code}] Ping #{idx+1}/{len(sample_points)}: ({pt[0]:.4f}, {pt[1]:.4f}) "
                    f"-> Remaining: {res.remaining_distance_km:.1f}km, ETA: {res.remaining_duration_min:.1f}min"
                )
                if delay > 0:
                    time.sleep(delay)

            simulated_count += 1

        print(f"Simulation completed successfully for {simulated_count} routes.")
        return 0
    except Exception as e:
        print(f"ERROR: Simulation failed: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


def seed_demo_command() -> int:
    """Seed demo and baseline data into database (strictly prohibited in production)."""
    env = (settings.ENVIRONMENT or "").strip().lower()
    if env == "production":
        print("ERROR: Demo data seeding is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
        return 1

    print(f"Seeding demo data for environment: {settings.ENVIRONMENT}...")
    db = SessionLocal()
    try:
        from app.services.demo_seed_service import seed_tamil_nadu_demo_network

        init_db(db)
        tn_stats = seed_tamil_nadu_demo_network(db)
        print(f"Demo data successfully seeded (Tamil Nadu network: {tn_stats}).")
        return 0
    except Exception as e:
        print(f"ERROR: Failed to seed demo data: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


def check_db_command() -> int:
    """Check database connectivity."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("Database connectivity verified.")
        return 0
    except Exception as e:
        print(f"ERROR: Database check failed: {e}", file=sys.stderr)
        return 1


def import_tn_companies_command(csv_path: str | None = None, dry_run: bool = False) -> int:
    """Import or dry-run validate all Tamil Nadu logistics company GPS records into the database."""
    from app.services.tamil_nadu_company_service import import_tamil_nadu_companies

    db = SessionLocal()
    try:
        res = import_tamil_nadu_companies(db, csv_path=csv_path, dry_run=dry_run)
        mode = "DRY-RUN VALIDATION" if dry_run else "IMPORT"
        print(
            f"[{mode}] {res.csv_path}: "
            f"read={res.total_rows_read}, inserted={res.inserted}, updated={res.updated}, "
            f"skipped_dups={res.skipped_duplicates}, outside_tn={res.outside_tn_count}, "
            f"invalid_pins={res.invalid_pincode_count}, total_in_db={res.total_in_database}"
        )
        return 0 if res.outside_tn_count == 0 else 1
    except Exception as e:
        print(f"ERROR: Failed to import Tamil Nadu companies: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


def seed_tn_platform_command(
    profile: str = "standard",
    max_companies: int | None = None,
    staff_scale: str = "compact",
    parcels: int | None = None,
) -> int:
    """Seed small/standard/full Tamil Nadu operational profiles + private credentials CSV."""
    env = (settings.ENVIRONMENT or "").strip().lower()
    if env == "production":
        print("ERROR: Demo data seeding is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
        return 1
    from app.services.demo_seed_service import seed_tamil_nadu_platform

    db = SessionLocal()
    try:
        stats = seed_tamil_nadu_platform(
            db,
            profile=profile,
            max_companies=max_companies,
            staff_scale=staff_scale,
            parcel_count=parcels,
        )
        print(f"Tamil Nadu '{profile}' profile seeded: {stats}")
        return 0
    except Exception as e:
        print(f"ERROR: Failed to seed Tamil Nadu profile: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


def cleanup_tn_demo_command() -> int:
    """Remove is_demo=True operational records safely without modifying verified data."""
    env = (settings.ENVIRONMENT or "").strip().lower()
    if env == "production":
        print("ERROR: Cleanup command disabled in production.", file=sys.stderr)
        return 1
    from app.services.demo_seed_service import cleanup_tamil_nadu_demo_data

    db = SessionLocal()
    try:
        res = cleanup_tamil_nadu_demo_data(db)
        print(f"Demo data cleaned safely: {res}")
        return 0
    finally:
        db.close()


def seed_demo_tn_command(
    companies: int = 4,
    branches: int = 2,
    hubs: int = 1,
    employees: int = 2,
    vehicles: int = 2,
    shipments: int = 8,
) -> int:
    """Seed configurable Tamil Nadu courier companies, hubs, branches, fleet, and shipments."""
    env = (settings.ENVIRONMENT or "").strip().lower()
    if env == "production":
        print("ERROR: Demo data seeding is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
        return 1
    from app.services.demo_seed_service import seed_tamil_nadu_demo_network

    db = SessionLocal()
    try:
        stats = seed_tamil_nadu_demo_network(
            db,
            companies_count=companies,
            branches_per_company=branches,
            hubs_per_company=hubs,
            employees_per_branch=employees,
            vehicles_per_branch=vehicles,
            shipments_count=shipments,
        )
        print(f"Tamil Nadu demo network seeded: {stats}")
        return 0
    except Exception as e:
        print(f"ERROR: Failed to seed Tamil Nadu demo network: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="LogiFlows Courier Management CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("seed-demo", help="Seed demo and baseline data (non-production only)")
    tn_demo_parser = subparsers.add_parser(
        "seed-demo-tn",
        help="Seed configurable Tamil Nadu courier network (non-production only)",
    )
    tn_demo_parser.add_argument("--companies", type=int, default=4)
    tn_demo_parser.add_argument("--branches", type=int, default=2)
    tn_demo_parser.add_argument("--hubs", type=int, default=1)
    tn_demo_parser.add_argument("--employees", type=int, default=2)
    tn_demo_parser.add_argument("--vehicles", type=int, default=2)
    tn_demo_parser.add_argument("--shipments", type=int, default=8)
    subparsers.add_parser("check-db", help="Verify database connectivity")

    tn_parser = subparsers.add_parser("import-tn-companies", help="Import or validate Tamil Nadu logistics CSV into database")
    tn_parser.add_argument("--csv", dest="csv_path", default=None, help="Optional path to CSV file")
    tn_parser.add_argument("--dry-run", action="store_true", help="Validate CSV without persisting database writes")

    seed_tn_parser = subparsers.add_parser("seed-tn", help="Provision small/standard/full Tamil Nadu operational profile")
    seed_tn_parser.add_argument("--profile", choices=["small", "standard", "full"], default="standard")
    seed_tn_parser.add_argument("--max-companies", type=int, default=None)
    seed_tn_parser.add_argument("--staff-scale", choices=["compact", "full"], default="compact")
    seed_tn_parser.add_argument("--parcels", type=int, default=None)

    subparsers.add_parser("cleanup-tn-demo", help="Safely remove synthetic is_demo records without deleting verified data")

    subparsers.add_parser("seed-madurai-chennai-case-study", help="Run deterministic Anna Nagar Madurai -> Velachery Chennai Phase 15 case study")
    subparsers.add_parser("benchmark-phase15", help="Run Phase 15 workload benchmarks across 10/50/100/500/1000 shipments")

    eco_parser = subparsers.add_parser(
        "import-tn-ecosystem",
        help="Import 2,238 TN companies, 2,238 demo branches, and 8,952 demo employees from LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv",
    )
    eco_parser.add_argument("--csv", dest="csv_path", default=None)
    eco_parser.add_argument("--max-rows", type=int, default=None)
    eco_parser.add_argument("--dry-run", action="store_true")
    eco_parser.add_argument("--no-demo-orgs", action="store_true")
    eco_parser.add_argument("--with-branch-logins", action="store_true")
    eco_parser.add_argument("--with-vehicles", action="store_true")
    eco_parser.add_argument("--with-hubs", action="store_true")

    sim_parser = subparsers.add_parser("simulate-drivers", help="Simulate live GPS driver telemetry on active routes")
    sim_parser.add_argument("--routes", type=int, default=5, help="Maximum number of active routes to simulate (default: 5)")
    sim_parser.add_argument("--steps", type=int, default=5, help="Number of telemetry pings per route (default: 5)")
    sim_parser.add_argument("--delay", type=float, default=0.2, help="Delay in seconds between pings (default: 0.2)")

    worker_parser = subparsers.add_parser("run-dispatch-worker", help="Run durable GPFD automatic dispatch worker")
    worker_parser.add_argument("--once", action="store_true", help="Process ready jobs once and exit")
    worker_parser.add_argument("--interval", type=float, default=1.0, help="Polling interval in seconds")

    subparsers.add_parser("benchmark-gpfd", help="Run GPFD dispatch latency, scaling, and fairness benchmarks")

    pw_parser = subparsers.add_parser(
        "reset-demo-passwords",
        help="Set all development/demo account passwords in the local DB (prohibited in production)",
    )
    pw_parser.add_argument("--password", default="Logi@123", help="Target development password (default: Logi@123)")

    prod_admin_parser = subparsers.add_parser(
        "init-prod-admin",
        help="Create or rotate initial production SUPER_ADMIN account with a unique strong password (>=14 chars)",
    )
    prod_admin_parser.add_argument("--email", required=True, help="Operator Super Admin email address")
    prod_admin_parser.add_argument("--password", required=True, help="Unique strong password (>=14 chars; shared demo passwords rejected)")
    prod_admin_parser.add_argument("--full-name", default="Platform Super Administrator")

    gps_clean_parser = subparsers.add_parser(
        "cleanup-stale-gps",
        help="Purge historical GPS telemetry rows older than retention policy (GPS_RETENTION_DAYS)",
    )
    gps_clean_parser.add_argument("--days", type=int, default=None, help="Retention window in days (defaults to GPS_RETENTION_DAYS)")

    ml_train_parser = subparsers.add_parser(
        "ml-train",
        help="Execute governed Phase 16 ETA & delay model training and evaluation against deterministic baseline",
    )
    ml_train_parser.add_argument("--synthetic", action="store_true", help="Permit synthetic Tamil Nadu scenario dataset when real history is insufficient")
    ml_train_parser.add_argument("--shipments", type=int, default=5000, help="Synthetic shipment count (default: 5000)")
    ml_train_parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed")
    ml_train_parser.add_argument("--activate", action="store_true", help="Activate winner if it outperforms baseline")

    subparsers.add_parser("ml-monitor", help="Compute and store a Phase 16 MLOps monitoring snapshot")

    pw_worker = subparsers.add_parser("run-platform-worker", help="Run unified Phase 17 reliable background worker")
    pw_worker.add_argument("--once", action="store_true", help="Execute one worker sweep and exit")
    pw_worker.add_argument("--interval", type=float, default=1.0, help="Polling interval in seconds")

    ret_parser = subparsers.add_parser("cleanup-retention", help="Inspect or apply Phase 17 retention cleanup safely")
    ret_parser.add_argument("--apply", action="store_true", help="Actually delete expired rows (default is dry-run)")
    ret_parser.add_argument("--outbox-days", type=int, default=None)

    seed_reg_parser = subparsers.add_parser(
        "seed-region",
        help="Seed isolated district prototype dataset cleanly (e.g. virudhunagar_prototype; prohibited in production)",
    )
    seed_reg_parser.add_argument("--profile", default="virudhunagar_prototype")
    seed_reg_parser.add_argument("--seed", type=int, default=1812026)
    seed_reg_parser.add_argument("--parcels", type=int, default=150)
    seed_reg_parser.add_argument("--customers", type=int, default=50)
    seed_reg_parser.add_argument("--dry-run", action="store_true")
    seed_reg_parser.add_argument("--validate-only", action="store_true")
    seed_reg_parser.add_argument("--skip-ml", action="store_true")

    seed_feat_parser = subparsers.add_parser(
        "seed-features",
        help="Ensure at least N sample records across every platform feature in Virudhunagar prototype",
    )
    seed_feat_parser.add_argument("--min", type=int, default=10, help="Minimum records per operational feature (default: 10)")
    seed_feat_parser.add_argument("--skip-ml", action="store_true")
    seed_feat_parser.add_argument("--no-rtdb", action="store_true")

    db_maint_parser = subparsers.add_parser(
        "db-maintain",
        help="Verify Neon/PostgreSQL schema alignment, prune heartbeat bloat, sync sequences, and run VACUUM ANALYZE",
    )
    db_maint_parser.add_argument("--keep-heartbeats", type=int, default=10)
    db_maint_parser.add_argument("--no-vacuum", action="store_true")

    args = parser.parse_args()

    if args.command == "seed-demo":
        sys.exit(seed_demo_command())
    elif args.command == "seed-demo-tn":
        sys.exit(
            seed_demo_tn_command(
                companies=args.companies,
                branches=args.branches,
                hubs=args.hubs,
                employees=args.employees,
                vehicles=args.vehicles,
                shipments=args.shipments,
            )
        )
    elif args.command == "check-db":
        sys.exit(check_db_command())
    elif args.command == "import-tn-companies":
        sys.exit(import_tn_companies_command(csv_path=args.csv_path, dry_run=args.dry_run))
    elif args.command == "seed-tn":
        sys.exit(
            seed_tn_platform_command(
                profile=args.profile,
                max_companies=args.max_companies,
                staff_scale=args.staff_scale,
                parcels=args.parcels,
            )
        )
    elif args.command == "cleanup-tn-demo":
        sys.exit(cleanup_tn_demo_command())
    elif args.command == "seed-madurai-chennai-case-study":
        from app.services.madurai_chennai_case_study import run_madurai_chennai_case_study
        db = SessionLocal()
        try:
            init_db(db)
            summary = run_madurai_chennai_case_study(db)
            print(f"Madurai -> Chennai Case Study completed: {summary}")
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "benchmark-phase15":
        from app.services.madurai_chennai_case_study import run_phase15_workload_benchmarks
        print(f"Phase 15 Benchmarks: {run_phase15_workload_benchmarks()}")
        sys.exit(0)
    elif args.command == "import-tn-ecosystem":
        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            print("ERROR: Demo ecosystem import is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
            sys.exit(1)
        from app.services.branch_employee_importer import import_tn_branch_employee_dataset
        db = SessionLocal()
        try:
            init_db(db)
            summary = import_tn_branch_employee_dataset(
                db=db,
                csv_path=args.csv_path,
                max_rows=args.max_rows,
                dry_run=args.dry_run,
                enable_demo_orgs=not args.no_demo_orgs,
                import_branch_logins=args.with_branch_logins,
                seed_vehicles=args.with_vehicles,
                seed_demo_hubs=args.with_hubs,
            )
            print(f"Ecosystem Import Summary: {summary}")
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "simulate-drivers":
        sys.exit(simulate_drivers_command(max_routes=args.routes, steps_per_route=args.steps, delay=args.delay))
    elif args.command == "run-dispatch-worker":
        from app.services.gpfd.worker import DispatchWorker
        if args.once:
            db = SessionLocal()
            try:
                res = DispatchWorker.run_once(db)
                print(f"Dispatch worker single pass: {res}")
                sys.exit(0)
            finally:
                db.close()
        else:
            from app.models.auto_dispatch import DispatchPolicy

            print(f"Starting durable GPFD dispatch worker (poll interval={args.interval}s, mode={'manual' if settings.is_manual_mode else 'auto'})...")
            try:
                while True:
                    db = SessionLocal()
                    try:
                        should_run = (not settings.is_manual_mode) or settings.AUTO_PICKUP_ASSIGNMENT_ENABLED
                        if not should_run:
                            should_run = (
                                db.query(DispatchPolicy.id)
                                .filter(DispatchPolicy.auto_dispatch_enabled == True)
                                .first()
                                is not None
                            )
                        if should_run:
                            DispatchWorker.run_once(db)
                        if settings.ML_ENABLED:
                            from app.ml.worker import MLWorker

                            MLWorker.run_once(db, max_jobs=2)
                    finally:
                        db.close()
                    time.sleep(max(0.2, args.interval))
            except KeyboardInterrupt:
                sys.exit(0)
    elif args.command == "benchmark-gpfd":
        import json
        from app.services.gpfd.benchmark import run_gpfd_benchmark_suite

        report = run_gpfd_benchmark_suite()
        print(json.dumps(report, indent=2))
        sys.exit(0)
    elif args.command == "reset-demo-passwords":
        env = (settings.ENVIRONMENT or "").strip().lower()
        if env == "production":
            print("ERROR: Demo password reset is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
            sys.exit(1)
        from app.core.security import get_password_hash
        from app.models.user import User

        db = SessionLocal()
        try:
            new_hash = get_password_hash(args.password)
            updated = db.query(User).update({User.hashed_password: new_hash}, synchronize_session=False)
            db.commit()
            print(f"Updated password hash for {updated} account(s) in {settings.ENVIRONMENT} DB.")
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "init-prod-admin":
        from app.core.security import get_password_hash
        from app.database.init_db import init_production_db
        from app.models.user import User
        from app.models.enums import UserRole

        pw = (args.password or "").strip()
        if len(pw) < 14 or pw in {"Logi@123", "SuperAdmin@LogiFlows2026!", "AdminPassword2026!"}:
            print("ERROR: Production Super Admin password must be unique and at least 14 characters.", file=sys.stderr)
            sys.exit(1)
        db = SessionLocal()
        try:
            init_production_db(db)
            email_norm = args.email.strip().lower()
            existing = db.query(User).filter(User.email == email_norm).first()
            if existing:
                existing.hashed_password = get_password_hash(pw)
                existing.role = UserRole.SUPER_ADMIN
                existing.is_active = True
                existing.email_verified = True
                existing.is_demo = False
            else:
                db.add(
                    User(
                        email=email_norm,
                        hashed_password=get_password_hash(pw),
                        full_name=args.full_name.strip(),
                        role=UserRole.SUPER_ADMIN,
                        is_active=True,
                        email_verified=True,
                        is_demo=False,
                    )
                )
            db.commit()
            print(f"Production SUPER_ADMIN provisioned: {email_norm}")
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "cleanup-stale-gps":
        from datetime import datetime, timedelta, timezone
        from app.models.telemetry import DriverTelemetry

        retention_days = int(args.days or settings.GPS_RETENTION_DAYS or 90)
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        db = SessionLocal()
        try:
            deleted = (
                db.query(DriverTelemetry)
                .filter(DriverTelemetry.recorded_at < cutoff)
                .delete(synchronize_session=False)
            )
            db.commit()
            print(f"Cleaned {deleted} GPS telemetry point(s) older than {retention_days} days.")
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "ml-train":
        import json
        import secrets
        from app.ml.training import execute_training_run
        from app.models.ml import MLTrainingRun

        if args.synthetic and not settings.ml_synthetic_permitted:
            print("ERROR: Synthetic training is strictly disabled in production.", file=sys.stderr)
            sys.exit(1)
        db = SessionLocal()
        try:
            admin_user = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
            run = MLTrainingRun(
                run_code=f"MLCLI-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(2).upper()}",
                organization_id=None,
                task_type="FULL_SUITE",
                status="QUEUED",
                data_source="PENDING",
                is_synthetic=bool(args.synthetic),
                random_seed=args.seed,
                triggered_by_id=admin_user.id if admin_user else None,
            )
            db.add(run)
            db.commit()
            db.refresh(run)
            done = execute_training_run(
                db,
                training_run_id=run.id,
                actor=admin_user if args.activate else None,
                allow_synthetic_fallback=bool(args.synthetic),
                synthetic_shipment_count=args.shipments,
                allow_cross_company=True,
                auto_activate_if_better=bool(args.activate),
            )
            print(json.dumps({"run_code": done.run_code, "status": done.status, "summary": json.loads(done.comparison_summary_json or "{}"), "error": done.error_message}, indent=2))
            sys.exit(0 if done.status == "COMPLETED" else 1)
        finally:
            db.close()
    elif args.command == "ml-monitor":
        import json
        from app.ml.monitoring import compute_and_record_monitoring_snapshot

        db = SessionLocal()
        try:
            snap = compute_and_record_monitoring_snapshot(db, persist=True)
            print(json.dumps(snap, indent=2))
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "run-platform-worker":
        import json
        from app.services.platform_worker import PlatformWorker

        if args.once:
            db = SessionLocal()
            try:
                res = PlatformWorker.run_once(db, max_jobs=50)
                print(json.dumps(res, indent=2))
                sys.exit(0)
            finally:
                db.close()
        else:
            try:
                while True:
                    db = SessionLocal()
                    try:
                        PlatformWorker.run_once(db, max_jobs=25)
                    finally:
                        db.close()
                    time.sleep(max(0.5, args.interval))
            except KeyboardInterrupt:
                sys.exit(0)
    elif args.command == "cleanup-retention":
        import json
        from datetime import datetime, timedelta, timezone
        from app.models.reliability import PlatformBackgroundJob, WebhookReplayNonce
        from app.services.outbox_service import OutboxService

        db = SessionLocal()
        try:
            dry_run = not args.apply
            ob = OutboxService.cleanup_processed(db, older_than_days=args.outbox_days or settings.RETENTION_OUTBOX_DAYS, dry_run=dry_run)
            print(json.dumps({"dry_run": dry_run, "outbox": ob}, indent=2))
            sys.exit(0)
        finally:
            db.close()
    elif args.command == "seed-region":
        import json
        from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder

        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            print("ERROR: seed-region is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
            sys.exit(1)
        db = SessionLocal()
        try:
            if args.validate_only:
                res = VirudhunagarPrototypeSeeder.validate_only(db)
            else:
                res = VirudhunagarPrototypeSeeder.seed(
                    db,
                    profile=args.profile,
                    seed_value=args.seed,
                    parcel_count=args.parcels,
                    customer_count=args.customers,
                    dry_run=bool(args.dry_run),
                    train_ml=not bool(args.skip_ml),
                )
            print(json.dumps(res, indent=2, default=str))
            sys.exit(0)
        except Exception as exc:
            print(f"ERROR: seed-region failed: {exc}", file=sys.stderr)
            sys.exit(1)
        finally:
            db.close()
    elif args.command == "seed-features":
        import json
        from app.services.feature_sample_seed import FeatureSampleSeeder

        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            print("ERROR: seed-features is strictly prohibited in PRODUCTION environment.", file=sys.stderr)
            sys.exit(1)
        db = SessionLocal()
        try:
            res = FeatureSampleSeeder.seed_all_features(
                db,
                minimum_per_feature=args.min,
                train_ml=not bool(args.skip_ml),
                sync_firebase_rtdb=not bool(args.no_rtdb),
            )
            print(json.dumps(res, indent=2, default=str))
            sys.exit(0)
        except Exception as exc:
            print(f"ERROR: seed-features failed: {exc}", file=sys.stderr)
            sys.exit(1)
        finally:
            db.close()
    elif args.command == "db-maintain":
        import json
        from app.services.database_maintenance import DatabaseMaintenanceService

        db = SessionLocal()
        try:
            res = DatabaseMaintenanceService.run_maintenance(
                db,
                keep_heartbeats=args.keep_heartbeats,
                vacuum_analyze=not bool(args.no_vacuum),
            )
            print(json.dumps(res, indent=2))
            sys.exit(0)
        finally:
            db.close()
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
