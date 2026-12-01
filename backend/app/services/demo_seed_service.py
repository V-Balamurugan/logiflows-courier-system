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
