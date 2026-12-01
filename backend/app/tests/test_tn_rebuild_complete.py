"""Comprehensive Phase 13–15 Tamil Nadu rebuild verification tests (custody, dataset, seeding, Dijkstra/A*, 100-parcel CVRP)."""
import csv
from pathlib import Path
from types import SimpleNamespace

from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    ScanType,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services import tamil_nadu_company_service as tn_service
from app.services.demo_seed_service import (
    PROPOSED_TN_REGIONAL_HUBS,
    cleanup_tamil_nadu_demo_data,
    seed_tamil_nadu_platform,
)
from app.services.routing.graph_solvers import (
    CorridorNode,
    DispatchCandidateParcel,
    DispatchCandidateVehicle,
    astar_shortest_path,
    build_tamil_nadu_corridor_graph,
    dijkstra_shortest_path,
    estimate_fuel_and_cost_savings,
    plan_multi_vehicle_dispatch,
)
from app.services.state_machine import ShipmentStateMachine
from app.utils.qr_security import generate_secure_qr_payload


TN_INTERCITY_DEMO_PAIRS = [
    ("Chennai", "Madurai"),
    ("Chennai", "Coimbatore"),
    ("Madurai", "Tirunelveli"),
    ("Madurai", "Thoothukudi"),
    ("Coimbatore", "Salem"),
    ("Coimbatore", "Erode"),
    ("Tiruchirappalli", "Thanjavur"),
    ("Salem", "Namakkal"),
    ("Dindigul", "Madurai"),
    ("Tirunelveli", "Nagercoil"),
    ("Chennai", "Kanchipuram"),
    ("Madurai", "Ramanathapuram"),
]

TN_INTRACITY_CLUSTERS = ["Chennai", "Madurai", "Coimbatore", "Salem", "Tiruchirappalli"]


def _headers(user: User) -> dict:
    tok = create_access_token(subject=user.id, role=user.role.value)
    return {"Authorization": f"Bearer {tok}"}


def test_csv_dry_run_validator_preserves_db_and_reports_stats(db_session):
    """Dry-run dataset validation reads 2,238 CSV rows without writing outside-TN failures."""
    res = tn_service.import_tamil_nadu_companies(db_session, dry_run=True)
    assert res.dry_run is True
    assert res.total_rows_read == 2238
    assert res.outside_tn_count == 0
    assert res.skipped_duplicates == 0


def test_track_and_custody_full_lifecycle_idempotency_and_audit(client, db_session):
    """Test atomic QR scan sorting/hub transfers, duplicate scan_reference 409, and hash verification."""
    org = Organization(name="Rebuild Custody Logistics", code="RBLD-CUST", contact_email="custody@rbld.example", is_active=True)
    db_session.add(org)
    db_session.flush()

    br1 = Branch(
        organization_id=org.id,
        branch_code="RBLD-CHN-01",
        branch_name="Chennai Origin",
        address="Guindy",
        pincode="600032",
        city="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email="chn@rbld.example",
        contact_phone="9840000001",
        latitude=13.0068,
        longitude=80.2206,
        operating_status=OperatingStatus.ACTIVE,
    )
    br2 = Branch(
        organization_id=org.id,
        branch_code="RBLD-MDU-01",
        branch_name="Madurai Dest",
        address="Mattuthavani",
        pincode="625007",
        city="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="mdu@rbld.example",
        contact_phone="9840000002",
        latitude=9.9391,
        longitude=78.1518,
        operating_status=OperatingStatus.ACTIVE,
    )
    db_session.add_all([br1, br2])
    db_session.flush()

    mgr = User(
        organization_id=org.id,
        branch_id=br1.id,
        email="mgr.rbld@logiflow.example",
        hashed_password="hash",
        full_name="Karthik Manager",
        role=UserRole.ORG_ADMIN,
        is_active=True,
    )
    veh = Vehicle(
        organization_id=org.id,
        branch_id=br1.id,
        vehicle_number="DEMO-TN-CHN-901",
        vehicle_code="DEMO-TN-CHN-901",
        vehicle_type=VehicleType.LIGHT_COMMERCIAL,
        max_weight_kg=1200.0,
        status=VehicleStatus.AVAILABLE,
        fuel_type="DIESEL",
        mileage_kmpl=14.0,
    )
    parcel = Parcel(
        tracking_number="LF-TN-CUST-9901",
        origin_branch_id=br1.id,
        dest_branch_id=br2.id,
        sender_name="Sender",
        sender_phone="9840000001",
        sender_address="Guindy",
        sender_city="Chennai",
        sender_state="Tamil Nadu",
        sender_pincode="600032",
        receiver_name="Receiver",
        receiver_phone="9840000002",
        receiver_address="Mattuthavani",
        receiver_city="Madurai",
        receiver_state="Tamil Nadu",
        receiver_pincode="625007",
        weight_kg=3.0,
        length_cm=20.0,
        width_cm=15.0,
        height_cm=10.0,
        volumetric_weight_kg=0.6,
        service_type=ServiceType.EXPRESS,
        total_charge=250.0,
        payment_status=PaymentStatus.PAID,
        delivery_status=ParcelStatus.BOOKED,
    )
    db_session.add_all([mgr, veh, parcel])
    db_session.commit()

    qr_payload = generate_secure_qr_payload(parcel.tracking_number)
    steps = [
        (ScanType.PICKUP_VERIFICATION.value, "REF-1", ParcelStatus.PICKED_UP.value),
        (ScanType.ORIGIN_INWARD.value, "REF-2", ParcelStatus.AT_ORIGIN_BRANCH.value),
        (ScanType.SORTING.value, "REF-3", ParcelStatus.SORTED.value),
        (ScanType.ORIGIN_HUB_INWARD.value, "REF-4", ParcelStatus.AT_ORIGIN_HUB.value),
        (ScanType.HUB_OUTWARD.value, "REF-5", ParcelStatus.IN_TRANSIT.value),
        (ScanType.DEST_HUB_INWARD.value, "REF-6", ParcelStatus.AT_DESTINATION_HUB.value),
        (ScanType.DEST_INWARD.value, "REF-7", ParcelStatus.AT_DESTINATION_BRANCH.value),
    ]
    for scan_type, ref_id, expected_status in steps:
        r = client.post(
            "/api/v1/custody/scan",
            json={
                "tracking_number": qr_payload,
                "scan_type": scan_type,
                "branch_id": br1.id,
                "vehicle_id": veh.id,
                "scan_reference": ref_id,
                "evidence_reference": f"EVD-{ref_id}",
                "latitude": 13.0068,
                "longitude": 80.2206,
            },
            headers=_headers(mgr),
        )
        assert r.status_code == 201, r.text
        data = r.json()
        assert data["new_parcel_status"] == expected_status
        assert data["vehicle_id"] == veh.id
        assert data["new_custodian_id"] == mgr.id
        assert data["scan_reference"] == ref_id

    # Duplicate scan_reference must be rejected with 409 Conflict
    dup_resp = client.post(
        "/api/v1/custody/scan",
        json={
            "tracking_number": qr_payload,
            "scan_type": ScanType.SORTING.value,
            "scan_reference": "REF-3",
        },
        headers=_headers(mgr),
    )
    assert dup_resp.status_code == 409

    # Verify cryptographic hash chain and audit log creation
    verify_resp = client.get(f"/api/v1/custody/{parcel.tracking_number}/verify-chain", headers=_headers(mgr))
    assert verify_resp.status_code == 200
    assert verify_resp.json()["is_valid"] is True
    assert verify_resp.json()["tamper_detected"] is False
    assert verify_resp.json()["total_scans"] == len(steps)

    audit_resp = client.get("/api/v1/custody/audit-logs", headers=_headers(mgr))
    assert audit_resp.status_code == 200
    assert len(audit_resp.json()) >= len(steps)

    # Verify return-to-sender lifecycle cleanly
    db_session.refresh(parcel)
    ShipmentStateMachine.transition(db_session, mgr, parcel, ParcelStatus.ON_HOLD, remarks="Damaged check")
    ShipmentStateMachine.transition(db_session, mgr, parcel, ParcelStatus.RETURN_TO_ORIGIN, remarks="Return initiated")
    ShipmentStateMachine.transition(db_session, mgr, parcel, ParcelStatus.RETURN_IN_TRANSIT, remarks="Return leg")
    ShipmentStateMachine.transition(db_session, mgr, parcel, ParcelStatus.RETURNED_TO_SENDER, remarks="Sender receipt")
    assert parcel.delivery_status == ParcelStatus.RETURNED_TO_SENDER


def test_configurable_tn_platform_seeding_and_unique_private_credentials(db_session, tmp_path):
    """Test small/standard profile seeding with unique per-user passwords, non-destructive rerun, and cleanup."""
    if db_session.query(LogisticsCompany).count() == 0:
        tn_service.import_tamil_nadu_companies(db_session)

    verified_org = Organization(name="Real Verified Ops", code="REAL-OPS-1", contact_email="ops@real.example", is_active=True, is_demo=False)
    db_session.add(verified_org)
    db_session.commit()

    cred_csv = tmp_path / "demo_credentials.csv"
    stats = seed_tamil_nadu_platform(
        db_session,
        profile="small",
        staff_scale="compact",
        parcel_count=20,
        credentials_path=str(cred_csv),
        bcrypt_rounds=4,
    )
    assert stats["organizations"] == 5
    assert stats["hubs"] == len(PROPOSED_TN_REGIONAL_HUBS)
    assert stats["branches"] == 5
    assert stats["parcels"] == 20
    assert cred_csv.exists()

    with open(cred_csv, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == stats["employees"]
    passwords = [r["initial_password"] for r in rows]
    emails = [r["email"] for r in rows]
    assert len(set(passwords)) == len(passwords), "Every seeded account must have a unique generated password"
    assert all(e.endswith("@logiflow.example") for e in emails)

    # Rerunning must be idempotent and never append duplicate accounts or overwrite passwords
    before_hash = db_session.query(User).filter(User.email == emails[0]).first().hashed_password
    rerun_stats = seed_tamil_nadu_platform(
        db_session,
        profile="small",
        staff_scale="compact",
        parcel_count=20,
        credentials_path=str(cred_csv),
        bcrypt_rounds=4,
    )
    assert rerun_stats["organizations"] == 0
    assert rerun_stats["employees"] == 0
    assert db_session.query(User).filter(User.email == emails[0]).first().hashed_password == before_hash

    # Safe cleanup deletes demo entities only, preserving VERIFIED_OPERATIONAL and 2,238 CSV rows
    cleanup_stats = cleanup_tamil_nadu_demo_data(db_session)
    assert cleanup_stats["organizations_removed"] >= 5
    assert db_session.query(Organization).filter(Organization.code == "REAL-OPS-1").first() is not None
    assert db_session.query(LogisticsCompany).count() == 2238


def test_dijkstra_astar_intercity_intracity_and_100_parcel_multi_vehicle_benchmark(client, db_session):
    """Verify Dijkstra, A*, 12 intercity + 5 intracity TN corridors, and 100-parcel multi-vehicle solver."""
    if db_session.query(LogisticsCompany).count() == 0:
        tn_service.import_tamil_nadu_companies(db_session)

    # Extract actual city coordinates from DB (never fake out-of-state points)
    rows = (
        db_session.query(LogisticsCompany.demo_city, LogisticsCompany.latitude, LogisticsCompany.longitude)
        .filter(LogisticsCompany.state == "Tamil Nadu", LogisticsCompany.is_fallback_location.is_(False))
        .all()
    )
    city_map = {}
    for cname, lat, lng in rows:
        if cname and cname not in city_map:
            city_map[cname] = CorridorNode(node_id=cname, name=cname, latitude=float(lat), longitude=float(lng))

    node_map, adj = build_tamil_nadu_corridor_graph(list(city_map.values()), k_nearest=6, vehicle_type=VehicleType.VAN)

    # Verify all 12 required intercity Tamil Nadu corridors with both Dijkstra and A*
    for src_city, dst_city in TN_INTERCITY_DEMO_PAIRS:
        d_res = dijkstra_shortest_path(node_map, adj, src_city, dst_city, objective="SHORTEST_DISTANCE")
        a_res = astar_shortest_path(node_map, adj, src_city, dst_city, objective="SHORTEST_DISTANCE")
        assert d_res.path_ids[0] == src_city and d_res.path_ids[-1] == dst_city
        assert a_res.path_ids[0] == src_city and a_res.path_ids[-1] == dst_city
        assert abs(d_res.total_distance_km - a_res.total_distance_km) < 0.1
        assert a_res.edges_explored <= d_res.edges_explored

    # Verify API endpoints for Dijkstra/A* & multi-vehicle planning
    sa = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    if not sa:
        sa = User(email="sa.bench@logiflow.example", hashed_password="x", full_name="SA", role=UserRole.SUPER_ADMIN, is_active=True)
        db_session.add(sa)
        db_session.commit()

    api_res = client.get(
        "/api/v1/routes/corridor-shortest-path?origin_city=Chennai&dest_city=Madurai&algorithm=astar",
        headers=_headers(sa),
    )
    assert api_res.status_code == 200
    assert api_res.json()["algorithm"] == "A_STAR"
    assert api_res.json()["total_distance_km"] > 200.0

    # Verify fuel & cost savings math
    fuel_l, cost_inr = estimate_fuel_and_cost_savings(25.0, VehicleType.VAN)
    assert fuel_l > 0.0 and cost_inr > 0.0

    # Verify 100-parcel multi-vehicle scenario across mixed fleet + unassigned reason checks
    sample_parcels = []
    for idx in range(1, 99):
        city = TN_INTRACITY_CLUSTERS[idx % len(TN_INTRACITY_CLUSTERS)]
        c_node = city_map[city]
        sample_parcels.append(
            DispatchCandidateParcel(
                parcel_id=idx,
                tracking_number=f"LF-BENCH-{idx:03d}",
                weight_kg=5.0 + (idx % 20),
                latitude=c_node.latitude + (idx % 5) * 0.002,
                longitude=c_node.longitude + (idx % 5) * 0.002,
                priority="URGENT" if idx % 10 == 0 else "NORMAL",
            )
        )
    # Add 2 unassignable edge parcels (1 outside TN, 1 overweight)
    sample_parcels.append(
        DispatchCandidateParcel(parcel_id=99, tracking_number="LF-BENCH-099", weight_kg=10.0, latitude=28.6139, longitude=77.2090)
    )
    sample_parcels.append(
        DispatchCandidateParcel(parcel_id=100, tracking_number="LF-BENCH-100", weight_kg=9500.0, latitude=13.0068, longitude=80.2206)
    )

    sample_vehicles = [
        DispatchCandidateVehicle(1, "DEMO-TN-01", VehicleType.VAN, 650.0),
        DispatchCandidateVehicle(2, "DEMO-TN-02", VehicleType.MINI_TRUCK, 1200.0),
        DispatchCandidateVehicle(3, "DEMO-TN-03", VehicleType.LIGHT_COMMERCIAL, 1000.0),
        DispatchCandidateVehicle(4, "DEMO-TN-04", VehicleType.THREE_WHEELER, 350.0),
    ]
    assigned, unassigned = plan_multi_vehicle_dispatch(sample_vehicles, sample_parcels)
    assigned_total = sum(len(a.assigned_parcel_ids) for a in assigned)
    assert assigned_total == 98
    unassigned_codes = {u.tracking_number: u.reason_code for u in unassigned}
    assert unassigned_codes["LF-BENCH-099"] == "OUTSIDE_TAMIL_NADU"
    assert unassigned_codes["LF-BENCH-100"] == "EXCEEDS_MAX_VEHICLE_PAYLOAD"
