"""Safe, idempotent, transaction-safe importer for LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv (2,238 companies, 2,238 branches, 8,952 employees)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.models.branch import Branch
from app.models.enums import (
    OperatingStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.geography_service import is_valid_tn_pincode, point_in_tamil_nadu, resolve_tamil_nadu_district

DEFAULT_CSV_CANDIDATES: Tuple[Path, ...] = (
    Path(__file__).resolve().parents[2] / "data" / "LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv",
    Path.home() / "Downloads" / "LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv",
    Path.home() / "Desktop" / "LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv",
)

REGIONAL_DEMO_HUB_CITIES: Tuple[Tuple[str, str, str, float, float], ...] = (
    ("Chennai", "Chennai", "600032", 13.0067, 80.2206),
    ("Coimbatore", "Coimbatore", "641012", 11.0168, 76.9558),
    ("Madurai", "Madurai", "625007", 9.9482, 78.1565),
    ("Tiruchirappalli", "Tiruchirappalli", "620001", 10.7905, 78.7047),
    ("Salem", "Salem", "636004", 11.6643, 78.1460),
    ("Tirunelveli", "Tirunelveli", "627001", 8.7139, 77.7567),
)


def resolve_branch_employee_csv_path(explicit_path: Optional[str] = None) -> Path:
    if explicit_path:
        p = Path(explicit_path)
        if p.exists():
            return p
        raise FileNotFoundError(f"Uploaded CSV dataset not found at: {p}")
    for cand in DEFAULT_CSV_CANDIDATES:
        if cand.exists():
            return cand
    raise FileNotFoundError(
        "Could not locate LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv in backend/data, Downloads, or Desktop."
    )


def _to_bool(val: Any, default: bool = False) -> bool:
    if isinstance(val, bool):
        return val
    s = str(val or "").strip().lower()
    if s in {"1", "true", "yes", "y"}:
        return True
    if s in {"0", "false", "no", "n"}:
        return False
    return default


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(str(val or "").strip())
    except Exception:
        return default


def import_tn_branch_employee_dataset(
    db: Session,
    csv_path: Optional[str] = None,
    max_rows: Optional[int] = None,
    dry_run: bool = False,
    enable_demo_orgs: bool = True,
    import_branch_logins: bool = False,
    seed_vehicles: bool = False,
    vehicles_per_branch: int = 3,
    seed_demo_hubs: bool = False,
    bcrypt_rounds: int = 4,
    override_password: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Idempotently normalize and import companies, demo branches, 4-role employees,
    optional branch desk logins, demo hubs, and labeled DEMO-VEH-* vehicles.
    Never overwrites VERIFIED operational data or stores plaintext passwords.
    """
    t0 = time.perf_counter()
    resolved_csv = resolve_branch_employee_csv_path(csv_path)

    with open(resolved_csv, "r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        raw_rows = list(reader)

    if max_rows is not None and max_rows > 0:
        raw_rows = raw_rows[:max_rows]

    # Preload existing keys for fast O(1) idempotency & non-destructive skip checks
    existing_companies: Dict[str, LogisticsCompany] = {
        c.cin: c for c in db.query(LogisticsCompany).all()
    }
    existing_orgs_by_cin: Dict[str, Organization] = {
        o.company_cin: o for o in db.query(Organization).filter(Organization.company_cin.isnot(None)).all()
    }
    existing_orgs_by_code: Dict[str, Organization] = {
        o.code: o for o in db.query(Organization).all()
    }
    existing_branches_by_src: Dict[str, Branch] = {
        b.source_branch_id: b
        for b in db.query(Branch).filter(Branch.source_branch_id.isnot(None)).all()
    }
    existing_branch_codes = {b.branch_code for b in db.query(Branch.branch_code).all()}
    existing_emails = {u[0].lower() for u in db.query(User.email).all()}
    existing_vehicle_numbers = {v[0] for v in db.query(Vehicle.vehicle_number).all()}
    existing_branches_with_vehicles = {
        v[0] for v in db.query(Vehicle.branch_id).filter(Vehicle.branch_id.isnot(None)).all()
    }

    stats: Dict[str, Any] = {
        "csv_path": str(resolved_csv),
        "dry_run": dry_run,
        "rows_scanned": len(raw_rows),
        "companies_imported": 0,
        "companies_updated": 0,
        "companies_skipped": 0,
        "organizations_created": 0,
        "organizations_skipped_verified": 0,
        "branches_imported": 0,
        "branches_skipped": 0,
        "employees_imported": 0,
        "employees_skipped": 0,
        "branch_logins_imported": 0,
        "hubs_generated": 0,
        "vehicles_generated": 0,
        "rejected_count": 0,
        "rejected_samples": [],
    }

    seen_cins = set()
    seen_branch_ids = set()
    vehicle_seq = len(existing_vehicle_numbers) + 1
    created_demo_orgs: List[Organization] = []

    # Pre-hash all non-empty demo passwords in parallel C threads (bcrypt releases GIL)
    pw_set = set()
    if override_password:
        pw_set.add(override_password)
    for row in raw_rows:
        for col in (
            "branch_manager_password",
            "operations_staff_password",
            "pickup_agent_password",
            "delivery_agent_password",
            "branch_password",
        ):
            val = override_password or (row.get(col) or "").strip()
            if val:
                pw_set.add(val)
    pw_list = list(pw_set)
    pw_hash_map: Dict[str, str] = {}
    if pw_list:
        with ThreadPoolExecutor(max_workers=8) as pool:
            hashed_vals = list(pool.map(lambda s: get_password_hash(s, rounds=bcrypt_rounds), pw_list))
        pw_hash_map = dict(zip(pw_list, hashed_vals))

    for row_idx, row in enumerate(raw_rows, start=1):
        cin = (row.get("cin") or "").strip().upper()
        comp_name = (row.get("company_name") or "").strip()
        branch_id_src = (row.get("branch_id") or "").strip()
        branch_name = (row.get("branch_name") or "").strip()
        branch_email = (row.get("branch_email") or "").strip().lower()

        if not cin or not comp_name or not branch_id_src or not branch_email:
            stats["rejected_count"] += 1
            if len(stats["rejected_samples"]) < 15:
                stats["rejected_samples"].append(
                    {"row": row_idx, "cin": cin or None, "reason": "Missing mandatory company/branch identifier or email"}
                )
            continue

        if cin in seen_cins or branch_id_src in seen_branch_ids:
            stats["rejected_count"] += 1
            if len(stats["rejected_samples"]) < 15:
                stats["rejected_samples"].append(
                    {"row": row_idx, "cin": cin, "reason": f"Duplicate CIN or branch_id in CSV ({branch_id_src})"}
                )
            continue
        seen_cins.add(cin)
        seen_branch_ids.add(branch_id_src)

        lat = _to_float(row.get("latitude"), 13.0827)
        lng = _to_float(row.get("longitude"), 80.2707)
        pincode = (row.get("pincode") or "600001").strip()
        demo_city = (row.get("demo_city") or "Chennai").strip()
        address = (row.get("registered_address") or f"{demo_city}, Tamil Nadu").strip()
        district = resolve_tamil_nadu_district(city=demo_city, address=address, lat=lat, lng=lng)
        service_cat = (row.get("service_category_inferred") or "Courier").strip()

        # 1. Company Master Upsert (non-destructive on verified records)
        comp = existing_companies.get(cin)
        if comp is None:
            comp = LogisticsCompany(
                cin=cin,
                company_name=comp_name[:500],
                service_category=service_cat[:64],
                cin_activity_code=(row.get("cin_activity_code") or "53200")[:20],
                registration_date=(row.get("registration_date") or "2020-01-01")[:32],
                registered_address=address[:1000],
                normalized_address=f"{address}, {demo_city}, Tamil Nadu - {pincode}".upper()[:1000],
                pincode=pincode[:20],
                is_valid_pincode=is_valid_tn_pincode(pincode),
                state=(row.get("state") or "Tamil Nadu")[:100],
                district=district,
                status=(row.get("status") or "Active")[:50],
                roc=(row.get("roc") or "RoC-Chennai")[:100],
                authorized_capital_inr=_to_float(row.get("authorized_capital_inr"), 0.0),
                paidup_capital_inr=_to_float(row.get("paidup_capital_inr"), 0.0),
                data_source=(row.get("data_source") or "ROC_TN_DATASET")[:100],
                classification_method=(row.get("classification_method") or "CIN_ACTIVITY")[:100],
                location_verification=(row.get("location_verification") or "not_geocoded")[:50],
                demo_city=demo_city[:100],
                latitude=lat,
                longitude=lng,
                gps_accuracy=(row.get("gps_accuracy") or "regional_demo_only")[:64],
                gps_is_synthetic=_to_bool(row.get("gps_is_synthetic"), True),
                gps_method=(row.get("gps_method") or "demo_city_centroid")[:100],
                is_demo=_to_bool(row.get("is_demo"), True),
                is_fallback_location=not point_in_tamil_nadu(lat, lng),
                source_type="IMPORTED_COMPANY_MASTER",
                source_reference=resolved_csv.name,
            )
            db.add(comp)
            existing_companies[cin] = comp
            stats["companies_imported"] += 1
        else:
            if comp.verification_status == "VERIFIED" or comp.source_type == "VERIFIED_OPERATIONAL":
                stats["companies_skipped"] += 1
            else:
                comp.district = comp.district or district
                comp.source_reference = resolved_csv.name
                stats["companies_updated"] += 1

        if not enable_demo_orgs:
            continue

        # 2. Organization Upsert (never overwrite verified production organizations!)
        org = existing_orgs_by_cin.get(cin)
        if org is not None:
            if not org.is_demo and org.onboarding_status in {"ACTIVE", "VERIFIED"}:
                stats["organizations_skipped_verified"] += 1
                continue
        else:
            code_base = f"TN-{cin[:45]}"
            if code_base in existing_orgs_by_code:
                org = existing_orgs_by_code[code_base]
            else:
                org = Organization(
                    name=f"{comp_name[:200]}",
                    code=code_base,
                    company_cin=cin,
                    contact_email=branch_email[:255],
                    contact_phone="+91-0000000000",
                    address=address[:500],
                    is_active=True,
                    source_type="DEMO_DATASET",
                    source_reference=resolved_csv.name,
                    verification_status="APPROXIMATE",
                    onboarding_status="DEMO_ONLY",
                    serviceable_districts=district or demo_city,
                    supported_service_types="STANDARD,EXPRESS",
                    is_demo=True,
                )
                db.add(org)
                db.flush()
                existing_orgs_by_cin[cin] = org
                existing_orgs_by_code[code_base] = org
                created_demo_orgs.append(org)
                stats["organizations_created"] += 1

        # 3. Demonstration Branch Upsert (preserving source branch_id)
        branch = existing_branches_by_src.get(branch_id_src)
        if branch is None:
            b_code = branch_id_src[:50]
            if b_code in existing_branch_codes:
                b_code = f"{b_code[:40]}-{row_idx}"
            branch = Branch(
                organization_id=org.id,
                branch_code=b_code,
                source_branch_id=branch_id_src,
                branch_name=(branch_name or f"{comp_name[:120]} - {demo_city}")[:255],
                is_hub=False,
                address=address[:500],
                pincode=pincode[:20],
                city=demo_city[:100],
                district=district,
                state="Tamil Nadu",
                country="India",
                contact_email=branch_email[:255],
                contact_phone="+91-0000000000",
                latitude=lat,
                longitude=lng,
                operating_status=OperatingStatus.ACTIVE,
                is_active=True,
                source_type="DEMO_DATASET",
                source_reference=resolved_csv.name,
                verification_status="APPROXIMATE",
                credentials_is_demo=_to_bool(row.get("credentials_is_demo"), True),
                is_demo=_to_bool(row.get("is_demo"), True),
            )
            db.add(branch)
            db.flush()
            existing_branches_by_src[branch_id_src] = branch
            existing_branch_codes.add(b_code)
            stats["branches_imported"] += 1
        else:
            stats["branches_skipped"] += 1

        # 4. Import 4 Individual Employee Role Accounts per Branch
        role_specs = [
            (
                (row.get("branch_manager_id") or "").strip(),
                (row.get("branch_manager_email") or "").strip().lower(),
                (row.get("branch_manager_password") or "").strip(),
                UserRole.BRANCH_MANAGER,
                "BRANCH_MANAGER",
                "Operations Management",
                f"Branch Manager ({branch_id_src})",
                None,
            ),
            (
                (row.get("operations_staff_id") or "").strip(),
                (row.get("operations_staff_email") or "").strip().lower(),
                (row.get("operations_staff_password") or "").strip(),
                UserRole.BRANCH_MANAGER,
                "OPERATIONS_STAFF",
                "Hub & Custody Desk",
                f"Operations Staff ({branch_id_src})",
                None,
            ),
            (
                (row.get("pickup_agent_id") or "").strip(),
                (row.get("pickup_agent_email") or "").strip().lower(),
                (row.get("pickup_agent_password") or "").strip(),
                UserRole.DELIVERY_AGENT,
                "PICKUP_AGENT",
                "First-Mile Pickup",
                f"Pickup Agent ({branch_id_src})",
                "BIKE,MOTORCYCLE,SCOOTER",
            ),
            (
                (row.get("delivery_agent_id") or "").strip(),
                (row.get("delivery_agent_email") or "").strip().lower(),
                (row.get("delivery_agent_password") or "").strip(),
                UserRole.DELIVERY_AGENT,
                "DELIVERY_AGENT",
                "Last-Mile Delivery",
                f"Delivery Agent ({branch_id_src})",
                "BIKE,MOTORCYCLE,SCOOTER,THREE_WHEELER,VAN",
            ),
        ]

        pickup_or_del_agent_id: Optional[int] = None
        for emp_code, email, raw_pw, u_role, role_type, dept, disp_name, licensed_types in role_specs:
            effective_pw = override_password or raw_pw
            if not email or not effective_pw:
                continue
            if email in existing_emails:
                stats["employees_skipped"] += 1
                continue
            user = User(
                organization_id=org.id,
                branch_id=branch.id,
                employee_code=emp_code[:32] if emp_code else None,
                designation=role_type.replace("_", " ").title()[:64],
                employee_role_type=role_type,
                department=dept,
                availability_status="AVAILABLE",
                email=email[:255],
                hashed_password=pw_hash_map.get(effective_pw) or get_password_hash(effective_pw, rounds=bcrypt_rounds),
                full_name=disp_name[:255],
                role=u_role,
                is_active=True,
                is_demo_branch_login=False,
                must_change_password=False,
                licensed_vehicle_types=licensed_types,
                shift_start="09:00:00",
                shift_end="18:00:00",
                source_type="DEMO_DATASET",
                source_reference=resolved_csv.name,
                verification_status="APPROXIMATE",
                is_demo=True,
            )
            db.add(user)
            existing_emails.add(email)
            stats["employees_imported"] += 1

        # Optional branch desk demonstration login (strictly scoped via is_demo_branch_login=True)
        branch_pw = override_password or (row.get("branch_password") or "").strip()
        if import_branch_logins and branch_email and branch_pw and branch_email not in existing_emails:
            b_user = User(
                organization_id=org.id,
                branch_id=branch.id,
                employee_code=branch_id_src[:32],
                designation="Branch Demo Desk",
                employee_role_type="BRANCH_DESK_DEMO",
                department="Branch Counter",
                availability_status="AVAILABLE",
                email=branch_email[:255],
                hashed_password=pw_hash_map.get(branch_pw) or get_password_hash(branch_pw, rounds=bcrypt_rounds),
                full_name=f"{branch.branch_name[:200]} [Demo Desk]",
                role=UserRole.BRANCH_MANAGER,
                is_active=True,
                is_demo_branch_login=True,
                must_change_password=False,
                source_type="DEMO_DATASET",
                source_reference=resolved_csv.name,
                verification_status="APPROXIMATE",
                is_demo=True,
            )
            db.add(b_user)
            existing_emails.add(branch_email)
            stats["branch_logins_imported"] += 1

        # 5. Optional clearly labelled DEMO-VEH-* generation (idempotent per branch)
        if seed_vehicles and vehicles_per_branch > 0 and branch.id not in existing_branches_with_vehicles:
            v_specs = [
                (VehicleType.MOTORCYCLE, 30.0),
                (VehicleType.SCOOTER, 25.0),
                (VehicleType.VAN, 650.0),
            ][:vehicles_per_branch]
            for idx_v, (v_type, cap_kg) in enumerate(v_specs):
                v_num = f"DEMO-VEH-{vehicle_seq:04d}"
                vehicle_seq += 1
                while v_num in existing_vehicle_numbers:
                    v_num = f"DEMO-VEH-{vehicle_seq:04d}"
                    vehicle_seq += 1
                veh = Vehicle(
                    organization_id=org.id,
                    branch_id=branch.id,
                    vehicle_number=v_num,
                    vehicle_code=v_num,
                    vehicle_type=v_type,
                    model=f"Demo {v_type.value.title()}",
                    max_weight_kg=cap_kg,
                    status=VehicleStatus.AVAILABLE,
                    assigned_employee_id=None,
                    current_latitude=lat,
                    current_longitude=lng,
                    is_active=True,
                    source_type="DEMO_GENERATED_FLEET",
                    source_reference="LogiFlows Configurable Demo Fleet",
                    verification_status="SYNTHETIC_DEMO",
                    is_demo=True,
                )
                db.add(veh)
                existing_vehicle_numbers.add(v_num)
                stats["vehicles_generated"] += 1
            existing_branches_with_vehicles.add(branch.id)

        # Flush periodically to bound memory overhead on 2,238 rows
        if row_idx % 250 == 0:
            db.flush()

    # 6. Optional demonstration hubs clearly tagged as fictional operational hubs
    if seed_demo_hubs and created_demo_orgs:
        hub_org = created_demo_orgs[0]
        for city, district, pin, hlat, hlng in REGIONAL_DEMO_HUB_CITIES:
            h_src = f"DEMO-HUB-{city.upper()[:6]}"
            if h_src in existing_branches_by_src or h_src in existing_branch_codes:
                continue
            hub = Branch(
                organization_id=hub_org.id,
                branch_code=h_src,
                source_branch_id=h_src,
                branch_name=f"{city} Demonstration Regional Hub [Fictional]",
                is_hub=True,
                hub_type="REGIONAL_HUB",
                handling_capacity_kg=12000.0,
                address=f"{city} Logistics Corridor, Tamil Nadu",
                pincode=pin,
                city=city,
                district=district,
                state="Tamil Nadu",
                country="India",
                contact_email=f"hub.{city.lower()}@demo.logiflows.in",
                contact_phone="+91-0000000000",
                latitude=hlat,
                longitude=hlng,
                operating_status=OperatingStatus.ACTIVE,
                is_active=True,
                source_type="DEMO_GENERATED_HUB",
                source_reference="Fictional Regional Demonstration Hub",
                verification_status="SYNTHETIC_DEMO",
                is_demo=True,
            )
            db.add(hub)
            existing_branches_by_src[h_src] = hub
            stats["hubs_generated"] += 1

    if dry_run:
        db.rollback()
    else:
        db.commit()

    stats["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return stats
