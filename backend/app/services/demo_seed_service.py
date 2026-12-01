"""Deterministic, configurable, non-destructive demonstration seeder backed by the imported Tamil Nadu company dataset."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import json

from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.models.branch import Branch
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    RouteObjective,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.tracking import TrackingHistory
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services import geography_service
from app.services import tamil_nadu_company_service as tn_service
from app.utils.qr_generator import generate_qr_base64


TN_CITY_HUB_ANCHORS = [
    ("Chennai", "Chennai", "600032", 13.0068, 80.2206, "Guindy Industrial Estate"),
    ("Coimbatore", "Coimbatore", "641012", 11.0168, 76.9558, "Gandhipuram Logistics Park"),
    ("Madurai", "Madurai", "625007", 9.9391, 78.1518, "Mattuthavani Freight Corridor"),
    ("Tiruchirappalli", "Tiruchirappalli", "620001", 10.7905, 78.7047, "Thillai Nagar Transit Terminal"),
    ("Salem", "Salem", "636004", 11.6643, 78.1460, "Five Roads Transport Hub"),
    ("Tirunelveli", "Tirunelveli", "627001", 8.7139, 77.7567, "Vannarpettai Dispatch Center"),
]


def _pick_courier_companies(db: Session, limit: int) -> List[LogisticsCompany]:
    """Select active Tamil Nadu Courier companies from distinct regions, prioritizing real dataset records."""
    candidates = (
        db.query(LogisticsCompany)
        .filter(
            LogisticsCompany.state == "Tamil Nadu",
            LogisticsCompany.service_category == "Courier",
            LogisticsCompany.is_fallback_location.is_(False),
        )
        .order_by(LogisticsCompany.company_name.asc(), LogisticsCompany.id.asc())
        .all()
    )
    if len(candidates) < limit:
        extra = (
            db.query(LogisticsCompany)
            .filter(
                LogisticsCompany.state == "Tamil Nadu",
                LogisticsCompany.is_fallback_location.is_(False),
            )
            .order_by(LogisticsCompany.company_name.asc(), LogisticsCompany.id.asc())
            .limit(limit * 5)
            .all()
        )
        seen_ids = {c.id for c in candidates}
        candidates.extend([c for c in extra if c.id not in seen_ids])

    picked: List[LogisticsCompany] = []
    seen_cities = set()
    for c in candidates:
        if len(picked) >= limit:
            break
        if c.demo_city not in seen_cities:
            picked.append(c)
            seen_cities.add(c.demo_city)

    for c in candidates:
        if len(picked) >= limit:
            break
        if c.id not in {x.id for x in picked}:
            picked.append(c)
    return picked


def seed_tamil_nadu_demo_network(
    db: Session,
    companies_count: int = 4,
    branches_per_company: int = 2,
    hubs_per_company: int = 1,
    employees_per_branch: int = 2,
    vehicles_per_branch: int = 2,
    shipments_count: int = 8,
) -> Dict[str, Any]:
    """
    Idempotently generate clearly labelled Tamil Nadu demonstration organizations,
    regional hubs, local branches, employees, vehicles, parcels, and a sample route
    linked strictly by CIN to the imported LogisticsCompany dataset.
    Never modifies VERIFIED_OPERATIONAL records where is_demo is False.
    """
    if db.query(LogisticsCompany).count() == 0 and tn_service.DEFAULT_TN_CSV_PATH.exists():
        tn_service.import_tamil_nadu_companies(db)

    companies = _pick_courier_companies(db, max(1, companies_count))
    if not companies:
        return {"companies_seeded": 0, "hubs_seeded": 0, "branches_seeded": 0, "employees_seeded": 0, "vehicles_seeded": 0, "shipments_seeded": 0}

    demo_pw_hash = get_password_hash("DemoOps@2026")
    stats = {
        "companies_seeded": 0,
        "hubs_seeded": 0,
        "branches_seeded": 0,
        "employees_seeded": 0,
        "vehicles_seeded": 0,
        "shipments_seeded": 0,
    }

    vehicle_cycle = [
        VehicleType.VAN,
        VehicleType.MOTORCYCLE,
        VehicleType.MINI_TRUCK,
        VehicleType.THREE_WHEELER,
        VehicleType.SCOOTER,
        VehicleType.TRUCK,
    ]
    designations_cycle = [
        ("Dispatcher", UserRole.BRANCH_MANAGER),
        ("Driver", UserRole.DELIVERY_AGENT),
        ("Pickup Employee", UserRole.DELIVERY_AGENT),
        ("Sorting Employee", UserRole.DELIVERY_AGENT),
    ]

    all_company_branches: List[List[Branch]] = []

    for c_idx, company in enumerate(companies, start=1):
        org_code = f"TN-DEMO-{c_idx:02d}"
        org = db.query(Organization).filter(Organization.code == org_code).first()
        if org is None:
            org = Organization(
                name=f"{company.company_name} [DEMO]",
                code=org_code,
                company_cin=company.cin,
                contact_email=f"ops.demo{c_idx}@logiflows.example",
                contact_phone=f"+91 44 4000 0{c_idx:03d}",
                address=company.registered_address[:500],
                is_active=True,
                source_type="DEMONSTRATION",
                source_reference=f"TN_DATASET_DEMO:{company.cin}",
                verification_status="UNVERIFIED",
                is_demo=True,
            )
            db.add(org)
            db.flush()
            stats["companies_seeded"] += 1
        elif org.is_demo and not org.company_cin:
            org.company_cin = company.cin
            db.flush()

        # Last seeded company omits hubs when companies_count >= 2 to demonstrate direct-branch topology
        effective_hubs = 0 if (companies_count >= 2 and c_idx == companies_count) else hubs_per_company
        created_hubs: List[Branch] = []
        created_branches: List[Branch] = []

        base_lat = float(company.resolved_latitude or company.latitude)
        base_lng = float(company.resolved_longitude or company.longitude)
        if base_lat < 8.0 or base_lat > 13.6:
            _, _, _, base_lat, base_lng, _ = TN_CITY_HUB_ANCHORS[0]

        for h_idx in range(1, effective_hubs + 1):
            hub_code = f"TNHUB-{c_idx:02d}-{h_idx:02d}"
            hub = db.query(Branch).filter(Branch.branch_code == hub_code).first()
            if hub is None:
                anchor = TN_CITY_HUB_ANCHORS[(c_idx + h_idx - 2) % len(TN_CITY_HUB_ANCHORS)]
                hub = Branch(
                    organization_id=org.id,
                    branch_code=hub_code,
                    branch_name=f"[DEMO HUB] {anchor[0]} Regional Sorting Hub",
                    is_hub=True,
                    hub_type="CENTRAL_HUB" if h_idx == 1 else "REGIONAL_HUB",
                    handling_capacity_kg=5000.0,
                    address=f"Plot {10 + h_idx}, {anchor[5]}, {anchor[0]}, Tamil Nadu",
                    pincode=anchor[2],
                    city=anchor[0],
                    district=anchor[1],
                    state="Tamil Nadu",
                    country="India",
                    contact_email=f"hub{c_idx}_{h_idx}@logiflows.example",
                    contact_phone=f"+91 44 410{c_idx} {h_idx:04d}",
                    latitude=round(anchor[3], 5),
                    longitude=round(anchor[4], 5),
                    operating_status=OperatingStatus.ACTIVE,
                    is_active=True,
                    source_type="DEMONSTRATION",
                    source_reference=f"TN_DEMO_HUB:{company.cin}",
                    verification_status="APPROXIMATE",
                    is_demo=True,
                )
                db.add(hub)
                db.flush()
                stats["hubs_seeded"] += 1
            created_hubs.append(hub)

        for b_idx in range(1, max(1, branches_per_company) + 1):
            br_code = f"TNBR-{c_idx:02d}-{b_idx:02d}"
            branch = db.query(Branch).filter(Branch.branch_code == br_code).first()
            anchor = TN_CITY_HUB_ANCHORS[(c_idx + b_idx - 1) % len(TN_CITY_HUB_ANCHORS)]
            parent_hub = created_hubs[(b_idx - 1) % len(created_hubs)] if created_hubs else None
            if branch is None:
                lat_offset = (b_idx - 1) * 0.018
                lng_offset = (b_idx - 1) * 0.014
                branch = Branch(
                    organization_id=org.id,
                    branch_code=br_code,
                    branch_name=f"[DEMO BRANCH] {anchor[0]} Dispatch Point {b_idx}",
                    is_hub=False,
                    hub_type="LOCAL_BRANCH",
                    parent_hub_id=parent_hub.id if parent_hub else None,
                    address=f"No. {20 + b_idx}, Service Road, {anchor[0]}, Tamil Nadu",
                    pincode=anchor[2],
                    city=anchor[0],
                    district=anchor[1],
                    state="Tamil Nadu",
                    country="India",
                    contact_email=f"branch{c_idx}_{b_idx}@logiflows.example",
                    contact_phone=f"+91 44 420{c_idx} {b_idx:04d}",
                    latitude=round(min(13.45, max(8.15, anchor[3] + lat_offset)), 5),
                    longitude=round(min(80.28, max(76.35, anchor[4] + lng_offset)), 5),
                    operating_status=OperatingStatus.ACTIVE,
                    is_active=True,
                    source_type="DEMONSTRATION",
                    source_reference=f"TN_DEMO_BRANCH:{company.cin}",
                    verification_status="APPROXIMATE",
                    is_demo=True,
                )
                db.add(branch)
                db.flush()
                stats["branches_seeded"] += 1
            created_branches.append(branch)

            # Seed employees per branch
            branch_drivers: List[User] = []
            for e_idx in range(1, max(1, employees_per_branch) + 1):
                emp_email = f"demo.emp.{c_idx}.{b_idx}.{e_idx}@logiflows.example"
                emp = db.query(User).filter(User.email == emp_email).first()
                desig_label, mapped_role = designations_cycle[(e_idx - 1) % len(designations_cycle)]
                if emp is None:
                    emp = User(
                        organization_id=org.id,
                        branch_id=branch.id,
                        employee_code=f"DEMO-E{c_idx}{b_idx}{e_idx}",
                        designation=desig_label,
                        department="Last-Mile Operations" if mapped_role == UserRole.DELIVERY_AGENT else "Branch Dispatch",
                        availability_status="AVAILABLE",
                        email=emp_email,
                        hashed_password=demo_pw_hash,
                        full_name=f"Demo {desig_label} #{c_idx}{b_idx}{e_idx}",
                        phone=f"+91 9000{c_idx} {b_idx:02d}{e_idx:03d}",
                        role=mapped_role,
                        is_active=True,
                        shift_start="08:30:00",
                        shift_end="18:30:00",
                        source_type="DEMONSTRATION",
                        source_reference=f"TN_DEMO_STAFF:{company.cin}",
                        verification_status="UNVERIFIED",
                        is_demo=True,
                    )
                    db.add(emp)
                    db.flush()
                    stats["employees_seeded"] += 1
                if mapped_role == UserRole.DELIVERY_AGENT:
                    branch_drivers.append(emp)
                if mapped_role == UserRole.BRANCH_MANAGER and not branch.manager_id:
                    branch.manager_id = emp.id

            # Seed vehicles per branch with unambiguous TN-DEMO identifiers
            for v_idx in range(1, max(1, vehicles_per_branch) + 1):
                veh_num = f"TNDEMO{c_idx:02d}{b_idx:02d}{v_idx:02d}"
                veh = db.query(Vehicle).filter(Vehicle.vehicle_number == veh_num).first()
                if veh is None:
                    vtype = vehicle_cycle[(c_idx + b_idx + v_idx) % len(vehicle_cycle)]
                    cap_map = {
                        VehicleType.BIKE: (35.0, 0.25),
                        VehicleType.MOTORCYCLE: (40.0, 0.3),
                        VehicleType.SCOOTER: (30.0, 0.25),
                        VehicleType.THREE_WHEELER: (350.0, 2.2),
                        VehicleType.VAN: (800.0, 6.0),
                        VehicleType.MINI_TRUCK: (1500.0, 10.0),
                        VehicleType.TRUCK: (4000.0, 24.0),
                    }
                    max_w, max_v = cap_map[vtype]
                    driver = branch_drivers[(v_idx - 1) % len(branch_drivers)] if branch_drivers else None
                    veh = Vehicle(
                        organization_id=org.id,
                        branch_id=branch.id,
                        vehicle_number=veh_num,
                        vehicle_type=vtype,
                        model=f"Demo {vtype.value.replace('_', ' ').title()}",
                        max_weight_kg=max_w,
                        max_volume_cbm=max_v,
                        status=VehicleStatus.AVAILABLE,
                        assigned_employee_id=driver.id if driver else None,
                        current_latitude=branch.latitude,
                        current_longitude=branch.longitude,
                        last_telemetry_at=datetime.now(timezone.utc),
                        is_active=True,
                        source_type="DEMONSTRATION",
                        source_reference=f"TN_DEMO_VEHICLE:{company.cin}",
                        verification_status="UNVERIFIED",
                        is_demo=True,
                    )
                    db.add(veh)
                    db.flush()
                    stats["vehicles_seeded"] += 1

        all_company_branches.append(created_branches)

    # Seed connected demo shipments across the first company (and spread any extra)
    now = datetime.now(timezone.utc)
    demo_statuses = [
        ParcelStatus.BOOKED,
        ParcelStatus.AT_ORIGIN_BRANCH,
        ParcelStatus.IN_TRANSIT,
        ParcelStatus.AT_DESTINATION_BRANCH,
        ParcelStatus.OUT_FOR_DELIVERY,
        ParcelStatus.DELIVERED,
    ]
    for s_idx in range(1, max(1, shipments_count) + 1):
        br_list = all_company_branches[(s_idx - 1) % len(all_company_branches)]
        orig_br = br_list[0]
        dest_br = br_list[-1] if len(br_list) > 1 else br_list[0]
        tracking_no = f"LF-TN-DEMO-{s_idx:03d}"
        existing_p = db.query(Parcel).filter(Parcel.tracking_number == tracking_no).first()
        if existing_p is None:
            st = demo_statuses[(s_idx - 1) % len(demo_statuses)]
            qr_data = generate_qr_base64(tracking_no)
            p = Parcel(
                tracking_number=tracking_no,
                origin_branch_id=orig_br.id,
                dest_branch_id=dest_br.id,
                sender_name=f"Demo Shipper {orig_br.city}",
                sender_phone="+91 98400 10000",
                sender_address=orig_br.address,
                sender_city=orig_br.city,
                sender_state="Tamil Nadu",
                sender_pincode=orig_br.pincode,
                receiver_name=f"Demo Consignee {dest_br.city}",
                receiver_phone="+91 98422 20000",
                receiver_address=dest_br.address,
                receiver_city=dest_br.city,
                receiver_state="Tamil Nadu",
                receiver_pincode=dest_br.pincode,
                origin_latitude=orig_br.latitude,
                origin_longitude=orig_br.longitude,
                dest_latitude=dest_br.latitude,
                dest_longitude=dest_br.longitude,
                weight_kg=4.5,
                length_cm=30.0,
                width_cm=22.0,
                height_cm=15.0,
                volumetric_weight_kg=1.98,
                service_type=ServiceType.EXPRESS,
                base_charge=120.0,
                weight_charge=90.0,
                service_charge=40.0,
                tax_amount=45.0,
                total_charge=295.0,
                payment_status=PaymentStatus.PAID,
                delivery_status=st,
                current_location=f"{dest_br.city if st in (ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED) else orig_br.city}",
                qr_code_data=qr_data,
                booking_date=now - timedelta(hours=12),
                expected_delivery_date=now + timedelta(days=1),
                actual_delivery_date=(now - timedelta(hours=1)) if st == ParcelStatus.DELIVERED else None,
                source_type="DEMONSTRATION",
                source_reference="TN_DEMO_SHIPMENT",
                verification_status="APPROXIMATE",
                is_demo=True,
            )
            db.add(p)
            db.flush()
            db.add(
                TrackingHistory(
                    parcel_id=p.id,
                    status=st,
                    branch_id=orig_br.id,
                    location_name=f"{orig_br.branch_name}, {orig_br.city}",
                    latitude=orig_br.latitude,
                    longitude=orig_br.longitude,
                    remarks=f"Demonstration shipment milestone ({st.value}).",
                    created_at=now - timedelta(hours=2),
                )
            )
            stats["shipments_seeded"] += 1

    # Seed one active Tamil Nadu demo route for immediate Live Map / Live Tracking showcase
    if all_company_branches and len(all_company_branches[0]) >= 1:
        primary_br = all_company_branches[0][0]
        dest_br = all_company_branches[0][-1]
        demo_route_code = "RTE-TN-DEMO-001"
        if not db.query(DeliveryRoute).filter(DeliveryRoute.route_code == demo_route_code).first():
            veh = (
                db.query(Vehicle)
                .filter(Vehicle.branch_id == primary_br.id, Vehicle.is_demo.is_(True))
                .first()
            )
            route = DeliveryRoute(
                route_code=demo_route_code,
                organization_id=primary_br.organization_id,
                branch_id=primary_br.id,
                vehicle_id=veh.id if veh else None,
                driver_id=veh.assigned_employee_id if veh else None,
                status=RouteStatus.IN_PROGRESS,
                is_active_dispatch=True,
                optimization_objective=RouteObjective.FASTEST,
                provider_used="osrm",
                is_fallback=False,
                return_to_hub=False,
                start_latitude=primary_br.latitude,
                start_longitude=primary_br.longitude,
                current_latitude=primary_br.latitude,
                current_longitude=primary_br.longitude,
                last_telemetry_at=now,
                total_distance_km=18.5,
                baseline_distance_km=22.0,
                distance_saved_km=3.5,
                estimated_duration_min=38.0,
                total_weight_kg=45.0,
                total_stops=2,
                completed_stops=1,
                route_geometry=json.dumps([
                    [primary_br.latitude, primary_br.longitude],
                    [(primary_br.latitude + (dest_br.latitude or primary_br.latitude)) / 2 + 0.01, (primary_br.longitude + (dest_br.longitude or primary_br.longitude)) / 2],
                    [dest_br.latitude or primary_br.latitude, dest_br.longitude or primary_br.longitude],
                ]),
                dispatched_at=now - timedelta(minutes=30),
                started_at=now - timedelta(minutes=25),
            )
            db.add(route)
            db.flush()
            db.add(
                RouteStop(
                    route_id=route.id,
                    sequence_order=1,
                    stop_type=RouteStopType.PICKUP,
                    status=RouteStopStatus.COMPLETED,
                    location_name=primary_br.branch_name,
                    address=primary_br.address,
                    latitude=primary_br.latitude,
                    longitude=primary_br.longitude,
                    eta_minutes_from_start=0.0,
                    completed_at=now - timedelta(minutes=20),
                )
            )
            db.add(
                RouteStop(
                    route_id=route.id,
                    sequence_order=2,
                    stop_type=RouteStopType.DELIVERY,
                    status=RouteStopStatus.EN_ROUTE,
                    location_name=dest_br.branch_name,
                    address=dest_br.address,
                    latitude=dest_br.latitude,
                    longitude=dest_br.longitude,
                    eta_minutes_from_start=38.0,
                )
            )
            if veh:
                veh.status = VehicleStatus.IN_TRANSIT

    db.commit()
    return stats


PROPOSED_TN_REGIONAL_HUBS = [
    ("Chennai", "Chennai Northern Regional Hub", "NORTHERN_REGIONAL_HUB", "600032", 13.0068, 80.2206, "Guindy Industrial Estate"),
    ("Coimbatore", "Coimbatore Western Regional Hub", "WESTERN_REGIONAL_HUB", "641012", 11.0168, 76.9558, "Gandhipuram Logistics Park"),
    ("Tiruchirappalli", "Tiruchirappalli Central Regional Hub", "CENTRAL_REGIONAL_HUB", "620001", 10.7905, 78.7047, "Thillai Nagar Transit Terminal"),
    ("Madurai", "Madurai Southern Regional Hub", "SOUTHERN_REGIONAL_HUB", "625007", 9.9391, 78.1518, "Mattuthavani Freight Corridor"),
    ("Salem", "Salem Northwest Regional Hub", "NORTHWEST_REGIONAL_HUB", "636004", 11.6643, 78.1460, "Five Roads Transport Hub"),
    ("Tirunelveli", "Tirunelveli Far-South Regional Hub", "FAR_SOUTH_REGIONAL_HUB", "627001", 8.7139, 77.7567, "Vannarpettai Dispatch Center"),
    ("Thoothukudi", "Thoothukudi Coastal & Freight Hub", "COASTAL_FREIGHT_HUB", "628001", 8.7642, 78.1348, "Harbour Express Freight Terminal"),
    ("Thanjavur", "Thanjavur Delta Regional Hub", "DELTA_REGIONAL_HUB", "613001", 10.7870, 79.1378, "Medical College Road Hub"),
]

CITY_SHORT_CODES = {
    "Chennai": "CHN",
    "Kanchipuram": "KCP",
    "Tiruvallur": "TVR",
    "Coimbatore": "CBE",
    "Thoothukudi": "TTK",
    "Madurai": "MDU",
    "Namakkal": "NMK",
    "Salem": "SLM",
    "Krishnagiri": "KRG",
    "Thanjavur": "TJ",
    "Tirunelveli": "TNV",
    "Tiruchirappalli": "TRY",
    "Vellore": "VLR",
    "Erode": "ERD",
    "Nagercoil": "NGC",
    "Karur": "KRR",
    "Dindigul": "DGL",
    "Tiruppur": "TPR",
    "Sivaganga": "SVG",
    "Cuddalore": "CDL",
    "Ramanathapuram": "RMD",
    "Dharmapuri": "DMP",
    "Pudukkottai": "PDK",
    "Viluppuram": "VPM",
    "Nagapattinam": "NGP",
    "Virudhunagar": "VDN",
    "Tindivanam": "TDV",
    "Perambalur": "PBL",
    "Chengalpattu": "CGL",
}

TN_FIRST_NAMES = [
    "Karthik", "Suresh", "Divya", "Meenakshi", "Aravind", "Priya", "Senthil", "Kavitha",
    "Vignesh", "Nandhini", "Prakash", "Lavanya", "Saravanan", "Deepika", "Murugan", "Anitha",
]
TN_LAST_NAMES = [
    "Subramanian", "Sundaram", "Natarajan", "Raghavan", "Balasubramanian", "Venkatesh",
    "Rajendran", "Ganesan", "Krishnamurthy", "Palanisamy", "Chelliah", "Manoharan",
]


def _generate_strong_password(length: int = 16) -> str:
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%^&*"),
    ] + [secrets.choice(alphabet) for _ in range(length - 4)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def _select_profile_companies(db: Session, profile: str, max_companies: Optional[int] = None) -> List[LogisticsCompany]:
    all_tn = (
        db.query(LogisticsCompany)
        .filter(LogisticsCompany.state == "Tamil Nadu", LogisticsCompany.is_fallback_location.is_(False))
        .order_by(LogisticsCompany.service_category.asc(), LogisticsCompany.company_name.asc(), LogisticsCompany.id.asc())
        .all()
    )
    # Prioritize Courier companies and distinct city coverage across all 29 cities
    couriers = [c for c in all_tn if c.service_category == "Courier"]
    others = [c for c in all_tn if c.service_category != "Courier"]
    ordered = couriers + others

    by_city: Dict[str, LogisticsCompany] = {}
    for c in ordered:
        if c.demo_city and c.demo_city not in by_city:
            by_city[c.demo_city] = c

    city_leaders = list(by_city.values())
    leader_ids = {c.id for c in city_leaders}

    if profile == "small":
        limit = max_companies or 5
        return city_leaders[:limit]
    if profile == "standard":
        limit = max_companies or 29
        if len(city_leaders) >= limit:
            return city_leaders[:limit]
        extra = [c for c in ordered if c.id not in leader_ids]
        return (city_leaders + extra)[:limit]

    # Full configurable profile
    limit = max_companies or len(ordered)
    return (city_leaders + [c for c in ordered if c.id not in leader_ids])[:limit]


def seed_tamil_nadu_platform(
    db: Session,
    profile: str = "standard",
    max_companies: Optional[int] = None,
    staff_scale: str = "compact",
    parcel_count: Optional[int] = None,
    credentials_path: Optional[str] = None,
    bcrypt_rounds: int = 8,
) -> Dict[str, Any]:
    """
    Deterministic, configurable Tamil Nadu platform seeder supporting:
    - small: 5 orgs, top 5 cities, 25 sample parcels
    - standard: 29 orgs across all 29 cities, 8 proposed regional hubs, 29+ city branches,
      individual logiflow.example accounts with secure unique passwords saved only to
      artifacts/private/demo_credentials.csv, synthetic DEMO-TN fleet, and 500 classified parcels.
    - full: configurable across up to all 2,238 imported organizations.
    """
    import csv
    from pathlib import Path
    from app.core.config import settings

    if (settings.ENVIRONMENT or "").strip().lower() == "production":
        raise RuntimeError("Demo data seeding is strictly prohibited in production.")

    if db.query(LogisticsCompany).count() == 0 and tn_service.DEFAULT_TN_CSV_PATH.exists():
        tn_service.import_tamil_nadu_companies(db)

    profile = profile.lower().strip()
    if profile not in {"small", "standard", "full"}:
        raise ValueError(f"Unsupported seed profile '{profile}'. Use small, standard, or full.")

    companies = _select_profile_companies(db, profile, max_companies=max_companies)
    if not companies:
        return {"profile": profile, "organizations": 0, "hubs": 0, "branches": 0, "employees": 0, "vehicles": 0, "parcels": 0}

    cred_file = Path(credentials_path) if credentials_path else (Path(__file__).resolve().parents[3] / "artifacts" / "private" / "demo_credentials.csv")
    cred_file.parent.mkdir(parents=True, exist_ok=True)
    new_credential_rows: List[List[str]] = []

    stats: Dict[str, Any] = {
        "profile": profile,
        "organizations": 0,
        "hubs": 0,
        "branches": 0,
        "employees": 0,
        "vehicles": 0,
        "parcels": 0,
        "credentials_file": str(cred_file),
    }

    now = datetime.now(timezone.utc)
    all_branches: List[Branch] = []
    hub_by_city: Dict[str, Branch] = {}
    branch_drivers_map: Dict[int, List[User]] = {}
    branch_vehicles_map: Dict[int, List[Vehicle]] = {}
    org_customers_map: Dict[int, User] = {}

    def _ensure_user(
        *,
        email: str,
        full_name: str,
        role: UserRole,
        designation: str,
        department: str,
        org_obj: Organization,
        branch_obj: Optional[Branch],
        emp_code: str,
        hub_name: str = "",
    ) -> User:
        existing_u = db.query(User).filter(User.email == email).first()
        if existing_u is not None:
            return existing_u
        raw_pw = _generate_strong_password(16)
        u = User(
            organization_id=org_obj.id,
            branch_id=branch_obj.id if branch_obj else None,
            employee_code=emp_code,
            designation=designation,
            department=department,
            availability_status="AVAILABLE",
            email=email,
            hashed_password=get_password_hash(raw_pw, rounds=bcrypt_rounds),
            full_name=full_name,
            phone=f"+91 9{len(email) % 9 + 1}400 {abs(hash(email)) % 89999 + 10000:05d}",
            role=role,
            is_active=True,
            shift_start="08:30:00",
            shift_end="18:30:00",
            source_type="DEMONSTRATION",
            source_reference=f"TN_SEED:{profile}:{org_obj.company_cin}",
            verification_status="UNVERIFIED",
            is_demo=True,
        )
        db.add(u)
        db.flush()
        stats["employees"] += 1
        new_credential_rows.append([
            emp_code,
            full_name,
            org_obj.name,
            org_obj.code,
            branch_obj.branch_name if branch_obj else "",
            hub_name,
            designation,
            email,
            raw_pw,
            "/login",
        ])
        return u

    for idx, comp in enumerate(companies, start=1):
        org_code = f"TN-ORG-{idx:03d}"
        org = db.query(Organization).filter(Organization.code == org_code).first()
        if org is None:
            org = Organization(
                name=f"{comp.company_name} [DEMO]",
                code=org_code,
                company_cin=comp.cin,
                contact_email=f"ops.{org_code.lower()}@logiflow.example",
                contact_phone=f"+91 44 4500 {idx:04d}",
                address=(comp.registered_address or comp.demo_city or "Tamil Nadu")[:500],
                is_active=True,
                source_type="DEMONSTRATION",
                source_reference=f"TN_MASTER_CSV:{comp.cin}",
                verification_status=comp.verification_status or "APPROXIMATE",
                is_demo=True,
            )
            db.add(org)
            db.flush()
            stats["organizations"] += 1

        # Org Admin & Operations Manager per operational org
        oa_name = f"{TN_FIRST_NAMES[(idx * 3) % len(TN_FIRST_NAMES)]} {TN_LAST_NAMES[(idx * 5) % len(TN_LAST_NAMES)]}"
        _ensure_user(
            email=f"orgadmin.{org_code.lower().replace('-', '')}@logiflow.example",
            full_name=f"{oa_name} (Demo Org Admin)",
            role=UserRole.ORG_ADMIN,
            designation="Organization Admin",
            department="Corporate Administration",
            org_obj=org,
            branch_obj=None,
            emp_code=f"{org_code}-OA-01",
        )
        _ensure_user(
            email=f"opsmgr.{org_code.lower().replace('-', '')}@logiflow.example",
            full_name=f"Ops {oa_name} (Demo Operations Mgr)",
            role=UserRole.ORG_ADMIN,
            designation="Organization Operations Manager",
            department="Network Operations",
            org_obj=org,
            branch_obj=None,
            emp_code=f"{org_code}-OM-01",
        )

        # Ensure primary Org #1 receives all 8 proposed TN regional hubs for full corridor showcase
        city = comp.demo_city if comp.demo_city in CITY_SHORT_CODES else "Chennai"
        short_c = CITY_SHORT_CODES.get(city, "TNX")
        if idx == 1:
            for h_idx, (h_city, h_name, h_type, h_pin, h_lat, h_lng, h_addr) in enumerate(PROPOSED_TN_REGIONAL_HUBS, start=1):
                h_short = CITY_SHORT_CODES[h_city]
                h_code = f"TN-HUB-{h_short}-{h_idx:02d}"
                hub_obj = db.query(Branch).filter(Branch.branch_code == h_code).first()
                if hub_obj is None:
                    hub_obj = Branch(
                        organization_id=org.id,
                        branch_code=h_code,
                        branch_name=f"[DEMO HUB] {h_name}",
                        is_hub=True,
                        hub_type=h_type,
                        handling_capacity_kg=18000.0,
                        sorting_capacity_per_hr=450.0,
                        storage_capacity_kg=40000.0,
                        loading_capacity_kg=12000.0,
                        operating_hours="24x7",
                        serviceable_pincodes=h_pin,
                        address=f"{h_addr}, {h_city}",
                        pincode=h_pin,
                        city=h_city,
                        district=h_city,
                        state="Tamil Nadu",
                        country="India",
                        contact_email=f"hub.{h_short.lower()}@logiflow.example",
                        contact_phone=f"+91 44 4800 {h_idx:04d}",
                        latitude=h_lat,
                        longitude=h_lng,
                        operating_status=OperatingStatus.ACTIVE,
                        is_active=True,
                        source_type="DEMONSTRATION",
                        source_reference=f"TN_DEMO_HUB:{h_city}",
                        verification_status="APPROXIMATE",
                        is_demo=True,
                    )
                    db.add(hub_obj)
                    db.flush()
                    stats["hubs"] += 1
                hub_by_city[h_city] = hub_obj

                # Hub manager + fleet manager + drivers & heavy vehicles
                hm = _ensure_user(
                    email=f"hubmanager.{org_code.lower().replace('-', '')}.{h_short.lower()}hub01@logiflow.example",
                    full_name=f"{TN_FIRST_NAMES[h_idx % len(TN_FIRST_NAMES)]} {TN_LAST_NAMES[h_idx % len(TN_LAST_NAMES)]} (Hub Mgr)",
                    role=UserRole.BRANCH_MANAGER,
                    designation="Hub Manager",
                    department="Regional Sorting Hub",
                    org_obj=org,
                    branch_obj=hub_obj,
                    emp_code=f"{h_code}-HM-01",
                    hub_name=hub_obj.branch_name,
                )
                hub_obj.manager_id = hm.id
                hub_driver = _ensure_user(
                    email=f"driver.{org_code.lower().replace('-', '')}.{h_short.lower()}hub01.001@logiflow.example",
                    full_name=f"{TN_FIRST_NAMES[(h_idx + 4) % len(TN_FIRST_NAMES)]} Linehaul Driver",
                    role=UserRole.DELIVERY_AGENT,
                    designation="Driver",
                    department="Linehaul Fleet",
                    org_obj=org,
                    branch_obj=hub_obj,
                    emp_code=f"{h_code}-DRV-01",
                    hub_name=hub_obj.branch_name,
                )
                branch_drivers_map.setdefault(hub_obj.id, []).append(hub_driver)
                for hv_idx, hv_type in enumerate((VehicleType.MINI_TRUCK, VehicleType.MEDIUM_TRUCK, VehicleType.HEAVY_TRUCK, VehicleType.CONTAINER_TRUCK), start=1):
                    v_code = f"DEMO-TN-{h_short}-H{hv_idx:02d}"
                    hv = db.query(Vehicle).filter(Vehicle.vehicle_number == v_code).first()
                    if hv is None:
                        hv = Vehicle(
                            organization_id=org.id,
                            branch_id=hub_obj.id,
                            vehicle_number=v_code,
                            vehicle_code=v_code,
                            vehicle_type=hv_type,
                            model=f"Demo {hv_type.value.replace('_', ' ').title()}",
                            max_weight_kg=6000.0 if hv_type in (VehicleType.HEAVY_TRUCK, VehicleType.CONTAINER_TRUCK) else 3200.0,
                            max_volume_cbm=28.0,
                            fuel_type="DIESEL",
                            mileage_kmpl=4.5 if hv_type == VehicleType.HEAVY_TRUCK else 6.8,
                            status=VehicleStatus.AVAILABLE,
                            assigned_employee_id=hub_driver.id if hv_idx == 1 else None,
                            current_latitude=hub_obj.latitude,
                            current_longitude=hub_obj.longitude,
                            last_telemetry_at=now,
                            is_active=True,
                            source_type="DEMONSTRATION",
                            source_reference=f"TN_DEMO_HUB_FLEET:{h_city}",
                            verification_status="UNVERIFIED",
                            is_demo=True,
                        )
                        db.add(hv)
                        db.flush()
                        stats["vehicles"] += 1
                    branch_vehicles_map.setdefault(hub_obj.id, []).append(hv)

        # Create primary city branch for this operational company
        br_code = f"TN-{short_c}-{idx:03d}"
        nearest_hub = hub_by_city.get(city) or (list(hub_by_city.values())[idx % len(hub_by_city)] if hub_by_city else None)
        br = db.query(Branch).filter(Branch.branch_code == br_code).first()
        if br is None:
            br_lat = float(comp.effective_latitude)
            br_lng = float(comp.effective_longitude)
            br = Branch(
                organization_id=org.id,
                branch_code=br_code,
                branch_name=f"[DEMO BRANCH] {city} Dispatch Office #{idx:02d}",
                is_hub=False,
                parent_hub_id=nearest_hub.id if (nearest_hub and nearest_hub.organization_id == org.id) else None,
                handling_capacity_kg=4500.0,
                sorting_capacity_per_hr=120.0,
                storage_capacity_kg=9000.0,
                loading_capacity_kg=3500.0,
                operating_hours="08:00-21:00",
                serviceable_pincodes=comp.pincode,
                address=(comp.registered_address or f"{city} Logistics Zone, Tamil Nadu")[:500],
                pincode=comp.pincode if geography_service.is_valid_tn_pincode(comp.pincode) else "600001",
                city=city,
                district=comp.district or city,
                state="Tamil Nadu",
                country="India",
                contact_email=f"branch.{br_code.lower()}@logiflow.example",
                contact_phone=f"+91 44 4900 {idx:04d}",
                latitude=br_lat,
                longitude=br_lng,
                operating_status=OperatingStatus.ACTIVE,
                is_active=True,
                source_type="DEMONSTRATION",
                source_reference=f"TN_DEMO_BRANCH:{comp.cin}",
                verification_status="APPROXIMATE",
                is_demo=True,
            )
            db.add(br)
            db.flush()
            stats["branches"] += 1
        all_branches.append(br)

        # Ensure Org #1 also has branches across all 29 cities when profile=standard
        br_roles = (
            [
                ("manager", UserRole.BRANCH_MANAGER, "Branch Manager", "Branch Operations"),
                ("branchadmin", UserRole.BRANCH_MANAGER, "Branch Admin", "Branch Administration"),
                ("booking", UserRole.BRANCH_MANAGER, "Booking Staff", "Booking Desk"),
                ("sorting", UserRole.DELIVERY_AGENT, "Sorting Staff", "Warehouse Sorting"),
                ("dispatcher", UserRole.BRANCH_MANAGER, "Dispatcher", "Fleet Dispatch"),
                ("driver", UserRole.DELIVERY_AGENT, "Driver", "Fleet Operations"),
                ("delivery", UserRole.DELIVERY_AGENT, "Delivery Agent", "Last-Mile Delivery"),
                ("support", UserRole.BRANCH_MANAGER, "Customer Support Staff", "Customer Care"),
            ]
            if staff_scale == "full"
            else [
                ("manager", UserRole.BRANCH_MANAGER, "Branch Manager", "Branch Operations"),
                ("booking", UserRole.BRANCH_MANAGER, "Booking Staff", "Booking Desk"),
                ("driver", UserRole.DELIVERY_AGENT, "Driver", "Fleet Operations"),
                ("delivery", UserRole.DELIVERY_AGENT, "Delivery Agent", "Last-Mile Delivery"),
            ]
        )

        br_slug = br_code.lower().replace("-", "")
        org_slug = org_code.lower().replace("-", "")
        b_drivers: List[User] = []
        for r_idx, (r_prefix, r_enum, r_desig, r_dept) in enumerate(br_roles, start=1):
            fname = TN_FIRST_NAMES[(idx + r_idx) % len(TN_FIRST_NAMES)]
            lname = TN_LAST_NAMES[(idx + r_idx * 2) % len(TN_LAST_NAMES)]
            emp = _ensure_user(
                email=f"{r_prefix}.{org_slug}.{br_slug}.001@logiflow.example",
                full_name=f"{fname} {lname}",
                role=r_enum,
                designation=r_desig,
                department=r_dept,
                org_obj=org,
                branch_obj=br,
                emp_code=f"{br_code}-E{r_idx:02d}",
                hub_name=nearest_hub.branch_name if nearest_hub else "",
            )
            if r_prefix == "manager":
                br.manager_id = emp.id
            if r_enum == UserRole.DELIVERY_AGENT:
                b_drivers.append(emp)
        branch_drivers_map[br.id] = b_drivers

        # Demo customer account per org for real customer bookings
        org_cust = _ensure_user(
            email=f"customer.{org_slug}@logiflow.example",
            full_name=f"Demo Customer ({city})",
            role=UserRole.CUSTOMER,
            designation="Customer",
            department="Consignors",
            org_obj=org,
            branch_obj=None,
            emp_code=f"{org_code}-CUST-01",
        )
        org_customers_map[org.id] = org_cust

        # Default branch fleet: two-wheeler, three-wheeler, van, mini truck, light commercial
        br_fleet_types = (
            [VehicleType.MOTORCYCLE, VehicleType.SCOOTER, VehicleType.VAN, VehicleType.LIGHT_COMMERCIAL, VehicleType.MINI_TRUCK]
            if staff_scale == "full"
            else [VehicleType.MOTORCYCLE, VehicleType.VAN, VehicleType.THREE_WHEELER, VehicleType.MINI_TRUCK]
        )
        b_vehicles: List[Vehicle] = []
        for fv_idx, vtype in enumerate(br_fleet_types, start=1):
            v_reg = f"DEMO-TN-{short_c}-{idx:02d}{fv_idx:02d}"
            veh = db.query(Vehicle).filter(Vehicle.vehicle_number == v_reg).first()
            if veh is None:
                drv = b_drivers[(fv_idx - 1) % len(b_drivers)] if (b_drivers and fv_idx <= len(b_drivers)) else None
                veh = Vehicle(
                    organization_id=org.id,
                    branch_id=br.id,
                    vehicle_number=v_reg,
                    vehicle_code=v_reg,
                    vehicle_type=vtype,
                    model=f"Demo {vtype.value.replace('_', ' ').title()}",
                    max_weight_kg=1200.0 if vtype in (VehicleType.MINI_TRUCK, VehicleType.LIGHT_COMMERCIAL) else (650.0 if vtype == VehicleType.VAN else 80.0),
                    max_volume_cbm=8.0 if vtype == VehicleType.MINI_TRUCK else 3.5,
                    fuel_type="EV" if vtype == VehicleType.SCOOTER else ("CNG" if vtype == VehicleType.THREE_WHEELER else "DIESEL"),
                    mileage_kmpl=42.0 if vtype in (VehicleType.MOTORCYCLE, VehicleType.SCOOTER) else 16.5,
                    status=VehicleStatus.AVAILABLE,
                    assigned_employee_id=drv.id if drv else None,
                    current_latitude=br.latitude,
                    current_longitude=br.longitude,
                    last_telemetry_at=now,
                    is_active=True,
                    source_type="DEMONSTRATION",
                    source_reference=f"TN_DEMO_FLEET:{comp.cin}",
                    verification_status="UNVERIFIED",
                    is_demo=True,
                )
                db.add(veh)
                db.flush()
                stats["vehicles"] += 1
            b_vehicles.append(veh)
        branch_vehicles_map[br.id] = b_vehicles

    # Generate classified sample parcels cleanly with exact scenario distribution
    if parcel_count is None:
        target_parcels = 500 if profile == "standard" else (25 if profile == "small" else 500)
    else:
        target_parcels = max(0, parcel_count)

    if target_parcels == 500:
        scenario_plan = (
            [("Local delivery", 100)]
            + [("Intercity delivery", 150)]
            + [("Hub-based shipment", 100)]
            + [("Express delivery", 50)]
            + [("Failed delivery", 25)]
            + [("Return-to-origin", 25)]
            + [("Heavy cargo", 25)]
            + [("Delayed shipment", 25)]
        )
    else:
        # Proportional distribution for smaller counts
        base_ratios = [
            ("Local delivery", 0.20),
            ("Intercity delivery", 0.30),
            ("Hub-based shipment", 0.20),
            ("Express delivery", 0.10),
            ("Failed delivery", 0.05),
            ("Return-to-origin", 0.05),
            ("Heavy cargo", 0.05),
            ("Delayed shipment", 0.05),
        ]
        scenario_plan = [(name, max(1, int(round(target_parcels * ratio)))) for name, ratio in base_ratios]

    existing_tn_parcels = {
        r[0]
        for r in db.query(Parcel.tracking_number).filter(Parcel.tracking_number.like("LF-TN-STD-%")).all()
    }
    p_seq = 0
    for scenario_name, count in scenario_plan:
        for _ in range(count):
            if p_seq >= target_parcels:
                break
            p_seq += 1
            t_num = f"LF-TN-STD-{p_seq:04d}"
            if t_num in existing_tn_parcels:
                continue

            orig_br = all_branches[(p_seq - 1) % len(all_branches)]
            if scenario_name == "Local delivery":
                dest_br = orig_br
            else:
                dest_br = all_branches[(p_seq + 3) % len(all_branches)]
                if dest_br.id == orig_br.id and len(all_branches) > 1:
                    dest_br = all_branches[(p_seq + 1) % len(all_branches)]

            status_map = {
                "Local delivery": ParcelStatus.DELIVERED if p_seq % 2 == 0 else ParcelStatus.OUT_FOR_DELIVERY,
                "Intercity delivery": ParcelStatus.IN_TRANSIT if p_seq % 3 != 0 else ParcelStatus.AT_DESTINATION_BRANCH,
                "Hub-based shipment": ParcelStatus.AT_ORIGIN_HUB if p_seq % 2 == 0 else ParcelStatus.SORTED,
                "Express delivery": ParcelStatus.OUT_FOR_DELIVERY if p_seq % 2 == 0 else ParcelStatus.IN_TRANSIT,
                "Failed delivery": ParcelStatus.DELIVERY_FAILED,
                "Return-to-origin": ParcelStatus.RETURN_TO_ORIGIN,
                "Heavy cargo": ParcelStatus.AT_ORIGIN_BRANCH,
                "Delayed shipment": ParcelStatus.ON_HOLD,
            }
            p_status = status_map[scenario_name]
            svc_type = ServiceType.EXPRESS if scenario_name == "Express delivery" else ServiceType.STANDARD
            wt = 68.0 if scenario_name == "Heavy cargo" else round(1.5 + (p_seq % 12) * 1.1, 2)
            base_c = 150.0 if svc_type == ServiceType.EXPRESS else 90.0
            wt_c = round(wt * 18.0, 2)
            tot_c = round((base_c + wt_c) * 1.18, 2)
            cust_user = org_customers_map.get(orig_br.organization_id)
            assigned_drv = (branch_drivers_map.get(orig_br.id) or [None])[0]
            assigned_veh = (branch_vehicles_map.get(orig_br.id) or [None])[0]

            parcel = Parcel(
                tracking_number=t_num,
                customer_id=cust_user.id if cust_user else None,
                origin_branch_id=orig_br.id,
                dest_branch_id=dest_br.id,
                current_custodian_id=assigned_drv.id if assigned_drv else None,
                current_branch_id=dest_br.id if p_status in (ParcelStatus.AT_DESTINATION_BRANCH, ParcelStatus.OUT_FOR_DELIVERY, ParcelStatus.DELIVERED) else orig_br.id,
                current_vehicle_id=assigned_veh.id if assigned_veh else None,
                parcel_category=scenario_name,
                priority="URGENT" if scenario_name == "Express delivery" else ("HEAVY" if scenario_name == "Heavy cargo" else "NORMAL"),
                sender_name=f"Demo Shipper #{p_seq:04d} ({orig_br.city})",
                sender_phone="+91 98400 00001",
                sender_address=orig_br.address,
                sender_city=orig_br.city,
                sender_state="Tamil Nadu",
                sender_pincode=orig_br.pincode,
                receiver_name=f"Demo Consignee #{p_seq:04d} ({dest_br.city})",
                receiver_phone="+91 98422 00002",
                receiver_address=dest_br.address,
                receiver_city=dest_br.city,
                receiver_state="Tamil Nadu",
                receiver_pincode=dest_br.pincode,
                origin_latitude=orig_br.latitude,
                origin_longitude=orig_br.longitude,
                dest_latitude=dest_br.latitude,
                dest_longitude=dest_br.longitude,
                weight_kg=wt,
                length_cm=45.0 if scenario_name == "Heavy cargo" else 28.0,
                width_cm=35.0 if scenario_name == "Heavy cargo" else 20.0,
                height_cm=30.0 if scenario_name == "Heavy cargo" else 14.0,
                volumetric_weight_kg=9.45 if scenario_name == "Heavy cargo" else 1.57,
                service_type=svc_type,
                base_charge=base_c,
                weight_charge=wt_c,
                service_charge=25.0,
                tax_amount=round(tot_c - (base_c + wt_c + 25.0), 2),
                total_charge=tot_c,
                payment_status=PaymentStatus.PAID,
                delivery_status=p_status,
                current_location=f"{orig_br.city if p_status in (ParcelStatus.BOOKED, ParcelStatus.AT_ORIGIN_BRANCH, ParcelStatus.SORTED, ParcelStatus.AT_ORIGIN_HUB) else dest_br.city}, Tamil Nadu",
                qr_code_data=generate_qr_base64(t_num),
                notes=f"Scenario: {scenario_name}",
                booking_date=now - timedelta(hours=(p_seq % 48) + 2),
                expected_delivery_date=now + timedelta(days=1),
                actual_delivery_date=(now - timedelta(hours=1)) if p_status == ParcelStatus.DELIVERED else None,
                source_type="DEMONSTRATION",
                source_reference=f"TN_SEED:{profile}:{scenario_name}",
                verification_status="APPROXIMATE",
                is_demo=True,
            )
            db.add(parcel)
            db.flush()
            db.add(
                TrackingHistory(
                    parcel_id=parcel.id,
                    from_status=ParcelStatus.BOOKED if p_status != ParcelStatus.BOOKED else None,
                    status=p_status,
                    source="DEMO_SEED",
                    branch_id=orig_br.id,
                    employee_id=assigned_drv.id if assigned_drv else None,
                    location_name=f"{orig_br.branch_name}, {orig_br.city}",
                    latitude=orig_br.latitude,
                    longitude=orig_br.longitude,
                    remarks=f"{scenario_name} synthetic dataset booking ({p_status.value}).",
                    created_at=now - timedelta(hours=1),
                )
            )
            stats["parcels"] += 1

    # Write newly generated unique account credentials only (never expose or reset existing passwords)
    if new_credential_rows:
        write_header = not cred_file.exists() or cred_file.stat().st_size == 0
        with open(cred_file, mode="a", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            if write_header:
                writer.writerow([
                    "employee_id",
                    "employee_name",
                    "organization_name",
                    "organization_code",
                    "branch_name",
                    "hub_name",
                    "role",
                    "email",
                    "initial_password",
                    "login_path",
                ])
            writer.writerows(new_credential_rows)

    db.commit()
    return stats


def cleanup_tamil_nadu_demo_data(db: Session) -> Dict[str, int]:
    """Safely remove demonstration records (is_demo=True) without touching VERIFIED operational rows or CSV companies."""
    demo_parcels = db.query(Parcel).filter(Parcel.is_demo.is_(True)).all()
    p_del = len(demo_parcels)
    for p in demo_parcels:
        db.delete(p)
    db.flush()

    demo_veh = db.query(Vehicle).filter(Vehicle.is_demo.is_(True)).delete(synchronize_session=False)
    demo_users = db.query(User).filter(User.is_demo.is_(True)).delete(synchronize_session=False)
    demo_branches = db.query(Branch).filter(Branch.is_demo.is_(True)).delete(synchronize_session=False)
    demo_orgs = db.query(Organization).filter(Organization.is_demo.is_(True)).delete(synchronize_session=False)
    db.commit()
    return {
        "parcels_removed": p_del,
        "vehicles_removed": int(demo_veh or 0),
        "users_removed": int(demo_users or 0),
        "branches_removed": int(demo_branches or 0),
        "organizations_removed": int(demo_orgs or 0),
    }
