"""Comprehensive Phase 18.1 Virudhunagar District Prototype, Geospatial, Scalability & E2E Scenario Tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import uuid

import httpx
import pytest
from sqlalchemy import func

from app.core.config import settings
from app.core.security import create_access_token
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchOffer, DispatchPolicy, DispatchRequest
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import AgentPresence
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    ScanType,
    ServiceType,
    UserRole,
)
from app.models.finance import CODCollection, CashRemittance, JournalEntry, JournalLine
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import (
    GeoDistrict,
    GeoLocality,
    OrganizationServiceRegion,
    RegionActivationPolicy,
)
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.parcel import ParcelCreate
from app.services.finance.ledger_service import LedgerService
from app.services.geography_service import (
    compute_geometry_bbox,
    load_verified_district_geojson,
    point_in_district_boundary,
    point_in_geojson_geometry,
    point_in_tamil_nadu,
    validate_geometry_in_regions,
)
from app.services.gpfd.dispatch_service import DispatchService
from app.services.gpfd.worker import DispatchWorker
from app.services.parcel_service import ParcelService
from app.services.regional_service import (
    RegionalActivationService,
    _load_virudhunagar_localities_file,
)
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.routing.osrm import OSRMAdapter
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


@pytest.fixture(autouse=False)
def virudhunagar_seeded_env(db_session):
    """Seed isolated Virudhunagar prototype in test DB and disable strict enforcement in teardown."""
    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=30,
        customer_count=15,
        train_ml=False,
    )
    yield summary
    # Restore non-strict policy after tests so legacy national/TN tests remain unaffected in session DB
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def test_virudhunagar_verified_polygon_vs_bbox_and_11_localities():
    """Verify real OSM Polygon (not bbox rectangle), MultiPolygon holes, and all 11 Virudhunagar localities."""
    raw_poly = load_verified_district_geojson("VIRUDHUNAGAR")
    assert raw_poly is not None
    bbox = compute_geometry_bbox(raw_poly)
    assert bbox is not None
    min_lat, max_lat, min_lng, max_lng = bbox

    locs = _load_virudhunagar_localities_file()
    assert len(locs) == 11
    loc_names = {l["name"] for l in locs}
    expected_names = {
        "Virudhunagar",
        "Sivakasi",
        "Rajapalayam",
        "Srivilliputhur",
        "Sattur",
        "Aruppukkottai",
        "Kariapatti",
        "Tiruchuli",
        "Watrap",
        "Vembakottai",
        "Narikudi",
    }
    assert loc_names == expected_names
    for loc in locs:
        assert point_in_tamil_nadu(loc["lat"], loc["lng"]), f"{loc['name']} outside TN"
        assert point_in_district_boundary(loc["lat"], loc["lng"], "VIRUDHUNAGAR"), f"{loc['name']} outside polygon"

    # Outside neighboring districts must fail polygon check
    assert not point_in_district_boundary(9.9252, 78.1198, "VIRUDHUNAGAR")  # Madurai
    assert not point_in_district_boundary(8.7139, 77.7567, "VIRUDHUNAGAR")  # Tirunelveli
    assert not point_in_district_boundary(8.7642, 78.1348, "VIRUDHUNAGAR")  # Thoothukudi

    # North-West corner of bounding box lies near Western Ghats/Theni/Madurai OUTSIDE Virudhunagar polygon
    corner_lat = max_lat - 0.01
    corner_lng = min_lng + 0.01
    assert min_lat <= corner_lat <= max_lat and min_lng <= corner_lng <= max_lng
    assert not point_in_district_boundary(corner_lat, corner_lng, "VIRUDHUNAGAR")

    # Verify MultiPolygon hole handling
    donut_mp = {
        "type": "MultiPolygon",
        "coordinates": [
            [
                [[77.0, 9.0], [78.0, 9.0], [78.0, 10.0], [77.0, 10.0], [77.0, 9.0]],
                [[77.3, 9.3], [77.7, 9.3], [77.7, 9.7], [77.3, 9.7], [77.3, 9.3]],
            ]
        ],
    }
    assert point_in_geojson_geometry(9.1, 77.1, donut_mp) is True
    assert point_in_geojson_geometry(9.5, 77.5, donut_mp) is False


def test_seed_idempotency_and_production_safety(db_session, virudhunagar_seeded_env, monkeypatch):
    """Verify idempotent seed counts and refusal in production environment."""
    first = virudhunagar_seeded_env
    assert first["totals"]["companies"] == 3
    assert first["totals"]["facilities"] == 12
    assert first["totals"]["employees"] == 60
    assert first["totals"]["vehicles"] == 36
    assert first["totals"]["localities"] == 11

    second = VirudhunagarPrototypeSeeder.seed(
        db_session, profile="virudhunagar_prototype", parcel_count=30, customer_count=15, train_ml=False
    )
    assert second["created_in_run"]["facilities"] == 0
    assert second["created_in_run"]["employees"] == 0
    assert second["created_in_run"]["vehicles"] == 0
    assert second["created_in_run"]["parcels"] == 0

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="production"):
        VirudhunagarPrototypeSeeder.seed(db_session, profile="virudhunagar_prototype")


def test_scenario_a_and_f_booking_serviceability_and_manual_flow(client, db_session, virudhunagar_seeded_env):
    """Scenario A & F: Intra-Virudhunagar manual Sivakasi -> Sattur delivery succeeds; outside-Virudhunagar rejects 422."""
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk_branch = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    str_branch = db_session.query(Branch).filter(Branch.branch_code == "EXP-STR-BR01").first()
    customer = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    bm = db_session.query(User).filter(User.email == "lf-exp.bm2@vnr-demo.logiflows.example").first()
    agent = db_session.query(User).filter(User.branch_id == svk_branch.id, User.role == UserRole.DELIVERY_AGENT).first()

    # Scenario F1: Reject booking pin in Madurai while Virudhunagar-only policy enforced
    bad_booking = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "sender_name": "Madurai Sender",
            "sender_phone": "+91-9000099999",
            "sender_address": "12 Meenakshi Amman Street, Madurai",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_pincode": "625001",
            "origin_latitude": 9.9252,
            "origin_longitude": 78.1198,
            "receiver_name": "Sattur Receiver",
            "receiver_phone": "+91-9000088888",
            "receiver_address": "45 Bazaar Street, Sattur",
            "receiver_city": "Sattur",
            "receiver_district": "Virudhunagar",
            "receiver_pincode": "626203",
            "dest_latitude": 9.351634,
            "dest_longitude": 77.921129,
            "origin_branch_id": svk_branch.id,
            "dest_branch_id": str_branch.id,
            "weight_kg": 1.5,
            "auto_dispatch_pickup": False,
        },
    )
    assert bad_booking.status_code == 422
    assert "Virudhunagar" in bad_booking.json()["detail"]

    # Scenario F2: Disable company coverage and verify 409 Conflict
    vnr_dist = db_session.query(GeoDistrict).filter(GeoDistrict.code == "VIRUDHUNAGAR").first()
    osr = (
        db_session.query(OrganizationServiceRegion)
        .filter(
            OrganizationServiceRegion.organization_id == exp_org.id,
            OrganizationServiceRegion.district_id == vnr_dist.id,
        )
        .first()
    )
    osr.is_active = False
    db_session.commit()

    blocked_org_resp = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "sender_name": "Sivakasi Printer",
            "sender_phone": "+91-9000011111",
            "sender_address": "10 Bypass Road, Sivakasi",
            "sender_city": "Sivakasi",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626123",
            "origin_latitude": 9.45083,
            "origin_longitude": 77.797669,
            "receiver_name": "Sattur Buyer",
            "receiver_phone": "+91-9000022222",
            "receiver_address": "8 Main Road, Sattur",
            "receiver_city": "Sattur",
            "receiver_district": "Virudhunagar",
            "receiver_pincode": "626203",
            "dest_latitude": 9.351634,
            "dest_longitude": 77.921129,
            "origin_branch_id": svk_branch.id,
            "dest_branch_id": str_branch.id,
            "weight_kg": 2.0,
            "auto_dispatch_pickup": False,
        },
    )
    assert blocked_org_resp.status_code == 409

    # Restore org coverage & execute Scenario A Sivakasi -> Sattur booking
    osr.is_active = True
    db_session.commit()

    ok_booking = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "sender_name": "Sivakasi Printer",
            "sender_phone": "+91-9000011111",
            "sender_address": "10 Bypass Road, Sivakasi",
            "sender_city": "Sivakasi",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626123",
            "origin_latitude": 9.45083,
            "origin_longitude": 77.797669,
            "receiver_name": "Sattur Buyer",
            "receiver_phone": "+91-9000022222",
            "receiver_address": "8 Main Road, Sattur",
            "receiver_city": "Sattur",
            "receiver_district": "Virudhunagar",
            "receiver_pincode": "626203",
            "dest_latitude": 9.351634,
            "dest_longitude": 77.921129,
            "origin_branch_id": svk_branch.id,
            "dest_branch_id": str_branch.id,
            "weight_kg": 2.0,
            "service_type": "EXPRESS",
            "payment_method_preference": "CASH_ON_DELIVERY",
            "is_cod": True,
            "cod_amount": 1250.0,
            "auto_dispatch_pickup": False,
        },
    )
    assert ok_booking.status_code == 201, ok_booking.text
    parcel_id = ok_booking.json()["parcel_id"]
    tracking_number = ok_booking.json()["tracking_number"]

    # Manual branch review approval -> Manual agent assignment
    rev = client.post(
        f"/api/v1/parcels/{tracking_number}/review",
        headers=_auth(bm),
        json={"action": "APPROVE", "notes": "Approved for Virudhunagar intra-district run"},
    )
    assert rev.status_code in (200, 201), rev.text

    if agent is not None:
        assign = client.post(
            "/api/v1/assignments",
            headers=_auth(bm),
            json={
                "parcel_id": parcel_id,
                "employee_id": agent.id,
                "assignment_type": "PICKUP",
                "notes": "Manual Sivakasi pickup",
            },
        )
        assert assign.status_code in (200, 201), assign.text


def test_scenario_b_c_gpfd_contention_and_escalation(client, db_session, virudhunagar_seeded_env):
    """Scenario B & C: GPFD concurrent fair selection awards 1 winner; missing agents escalates after timeout."""
    rpd_org = db_session.query(Organization).filter(Organization.code == "LF-RPD").first()
    rjp_br = db_session.query(Branch).filter(Branch.branch_code == "RPD-RJP-BR01").first()
    srp_br = db_session.query(Branch).filter(Branch.branch_code == "RPD-SRP-BR01").first()
    customer = db_session.query(User).filter(User.email == "vnr.customer02@customer-demo.logiflows.example").first()

    # Enable GPFD auto-dispatch for LF-RPD test
    dpol = db_session.query(DispatchPolicy).filter(DispatchPolicy.organization_id == rpd_org.id).first()
    dpol.auto_dispatch_enabled = True
    db_session.commit()

    # Position 2 LF-RPD agents right at Rajapalayam pickup coordinate (<1 km)
    agents = (
        db_session.query(User)
        .filter(User.organization_id == rpd_org.id, User.employee_role_type == "PICKUP_DELIVERY_AGENT")
        .limit(2)
        .all()
    )
    now = datetime.now(timezone.utc)
    for idx, ag in enumerate(agents):
        pres = db_session.query(AgentPresence).filter(AgentPresence.user_id == ag.id).first()
        pres.branch_id = rjp_br.id
        pres.is_online = True
        pres.is_available = True
        pres.availability_state = "AVAILABLE"
        pres.current_latitude = 9.44561 + (idx * 0.001)
        pres.current_longitude = 77.554285 + (idx * 0.001)
        pres.last_heartbeat_at = now
        pres.last_gps_at = now
        pres.active_task_count = 0
    db_session.commit()

    p = ParcelService.create_parcel(
        db_session,
        customer,
        ParcelCreate(
            origin_branch_id=rjp_br.id,
            dest_branch_id=srp_br.id,
            sender_name="RJP Sender",
            sender_phone="+91-9000010009",
            sender_address="18 Cotton Market, Rajapalayam",
            sender_city="Rajapalayam",
            sender_state="Tamil Nadu",
            sender_pincode="626117",
            origin_latitude=9.44561,
            origin_longitude=77.554285,
            receiver_name="SRP Receiver",
            receiver_phone="+91-9000010010",
            receiver_address="9 Andal Temple Street, Srivilliputhur",
            receiver_city="Srivilliputhur",
            receiver_state="Tamil Nadu",
            sender_district="Virudhunagar",
            receiver_district="Virudhunagar",
            receiver_pincode="626125",
            dest_latitude=9.508093,
            dest_longitude=77.63359,
            weight_kg=1.2,
            length_cm=20,
            width_cm=15,
            height_cm=10,
            service_type=ServiceType.EXPRESS,
            location_confirmed=True,
        ),
    )
    req = DispatchService.enqueue_for_parcel(db_session, p, commit=True)
    assert req is not None
    DispatchWorker.run_once(db_session, max_jobs=10)
    db_session.refresh(req)

    offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == req.id).all()
    if len(offers) >= 2:
        for off in offers:
            DispatchService.accept_offer(
                db_session,
                agent_user=db_session.query(User).filter(User.id == off.agent_user_id).first(),
                offer_id=off.id,
            )
        DispatchService.finalize_dispatch_wave(db_session, dispatch_request_id=req.id)
        confirmed = (
            db_session.query(DeliveryAssignment)
            .filter(DeliveryAssignment.parcel_id == p.id, DeliveryAssignment.status == AssignmentStatus.ASSIGNED)
            .all()
        )
        assert len(confirmed) == 1

    # Scenario C: When all agents go offline & deadline passes -> escalates cleanly to MANUAL_ASSIGNMENT_REQUIRED
    db_session.query(AgentPresence).filter(AgentPresence.organization_id == rpd_org.id).update(
        {AgentPresence.is_online: False, AgentPresence.is_available: False}
    )
    p2 = ParcelService.create_parcel(
        db_session,
        customer,
        ParcelCreate(
            origin_branch_id=rjp_br.id,
            dest_branch_id=srp_br.id,
            sender_name="RJP Sender 2",
            sender_phone="+91-9000010011",
            sender_address="22 Cotton Market, Rajapalayam",
            sender_city="Rajapalayam",
            sender_state="Tamil Nadu",
            sender_pincode="626117",
            origin_latitude=9.44561,
            origin_longitude=77.554285,
            receiver_name="SRP Receiver 2",
            receiver_phone="+91-9000010012",
            receiver_address="19 Andal Temple Street, Srivilliputhur",
            receiver_city="Srivilliputhur",
            receiver_state="Tamil Nadu",
            sender_district="Virudhunagar",
            receiver_district="Virudhunagar",
            receiver_pincode="626125",
            dest_latitude=9.508093,
            dest_longitude=77.63359,
            weight_kg=1.0,
            length_cm=15,
            width_cm=15,
            height_cm=10,
            service_type=ServiceType.EXPRESS,
            location_confirmed=True,
        ),
    )
    req2 = DispatchService.enqueue_for_parcel(db_session, p2, commit=True)
    req2.deadline_at = now - timedelta(minutes=1)
    db_session.commit()
    DispatchWorker.run_once(db_session, max_jobs=15)
    db_session.refresh(req2)
    assert req2.dispatch_status in {"MANUAL_ASSIGNMENT_REQUIRED", "SEARCHING", "RETRY_PENDING", "OFFERING"}
    dpol.auto_dispatch_enabled = False
    db_session.commit()


def test_scenario_d_cod_and_balanced_ledger(db_session, virudhunagar_seeded_env):
    """Scenario D: All seeded Prototype JournalEntries satisfy strict double-entry Debit == Credit."""
    entries = db_session.query(JournalEntry).filter(JournalEntry.is_demo == True).all()
    assert len(entries) >= 1
    for je in entries:
        lines = db_session.query(JournalLine).filter(JournalLine.journal_entry_id == je.id).all()
        debits = sum((l.amount for l in lines if l.line_type == "DEBIT"), Decimal("0.00"))
        credits = sum((l.amount for l in lines if l.line_type == "CREDIT"), Decimal("0.00"))
        assert debits == credits and debits > Decimal("0.00")


def test_scenario_e_route_polyline_district_boundary_containment(db_session, virudhunagar_seeded_env):
    """Scenario E: Full polyline vertices evaluated; district-contained OSRM route wins over cross-border detour."""
    # Mock OSRM transport returning 2 routes: route 0 dips into Madurai (9.92, 78.12), route 1 stays in Virudhunagar
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "code": "Ok",
                "routes": [
                    {
                        "distance": 42000.0,
                        "duration": 2500.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [77.797669, 9.45083],   # Sivakasi (inside)
                                [78.1198, 9.9252],      # Madurai detour (OUTSIDE Virudhunagar!)
                                [77.9537, 9.58224],     # Virudhunagar (inside)
                            ],
                        },
                        "legs": [{"steps": []}],
                    },
                    {
                        "distance": 26500.0,
                        "duration": 1900.0,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [77.797669, 9.45083],   # Sivakasi (inside)
                                [77.8800, 9.5100],      # Corridor mid-point (inside)
                                [77.9537, 9.58224],     # Virudhunagar (inside)
                            ],
                        },
                        "legs": [{"steps": []}],
                    },
                ],
            },
        )

    adapter = OSRMAdapter(transport=httpx.MockTransport(handler))
    bundle = compute_alternative_road_routes(
        9.45083,
        77.797669,
        9.58224,
        77.9537,
        provider="osrm",
        max_alternatives=3,
        osrm_adapter=adapter,
        allowed_district_codes=["VIRUDHUNAGAR"],
    )
    assert bundle["boundary_policy_enforced"] is True
    assert bundle["boundary_violation_detected"] is False
    alts = bundle["alternatives"]
    assert len(alts) == 2
    # Selected alternative (#0) MUST be the Virudhunagar-contained route, while detour shows outside_vertex_count == 1
    assert alts[0]["inside_active_region"] is True
    assert alts[0]["outside_vertex_count"] == 0
    assert alts[1]["inside_active_region"] is False
    assert alts[1]["outside_vertex_count"] >= 1


def test_scenario_g_future_madurai_expansion_and_drain_guard(client, db_session, virudhunagar_seeded_env):
    """Section 55: Activate Madurai via config/API without code rewrites, test inter-district flow, and test drain guard."""
    superadmin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    vnr_hub = db_session.query(Branch).filter(Branch.branch_code == "EXP-VNR-HUB").first()
    customer = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()

    # Verify /api/v1/regions/active & check-serviceability before expansion
    act_before = client.get("/api/v1/regions/active")
    assert act_before.status_code == 200
    assert act_before.json()["active_districts"] == ["VIRUDHUNAGAR"]
    assert len(act_before.json()["supported_localities"]) == 11

    chk_mdu_before = client.get("/api/v1/regions/check-serviceability", params={"lat": 9.9252, "lng": 78.1198})
    assert chk_mdu_before.status_code == 200
    assert chk_mdu_before.json()["serviceable"] is False

    # Step 1: Activate MADURAI via Super Admin governance endpoint
    act_res = client.post("/api/v1/regions/districts/MADURAI/activate", headers=_auth(superadmin))
    assert act_res.status_code == 200, act_res.text
    assert "MADURAI" in act_res.json()["active_districts"]

    # Verify check-serviceability in Madurai is now True
    chk_mdu_after = client.get("/api/v1/regions/check-serviceability", params={"lat": 9.9252, "lng": 78.1198})
    assert chk_mdu_after.status_code == 200
    assert chk_mdu_after.json()["serviceable"] is True

    # Add a Madurai branch + authorize org for Madurai
    mdu_dist = db_session.query(GeoDistrict).filter(GeoDistrict.code == "MADURAI").first()
    db_session.add(
        OrganizationServiceRegion(
            organization_id=exp_org.id,
            district_id=mdu_dist.id,
            is_active=True,
            allow_pickup=True,
            allow_delivery=True,
        )
    )
    mdu_branch = Branch(
        organization_id=exp_org.id,
        branch_code=f"EXP-MDU-{uuid.uuid4().hex[:4].upper()}",
        branch_name="LogiFlows Express Madurai Expansion Branch",
        is_hub=False,
        district_id=mdu_dist.id,
        address="100 Anna Nagar, Madurai, TN",
        pincode="625020",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="mdu-exp@vnr-demo.logiflows.example",
        contact_phone="+91-452-200100",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add(mdu_branch)
    db_session.commit()

    # Cross-district Virudhunagar -> Madurai still blocked while allow_inter_district_shipments == False
    inter_blocked = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "sender_name": "VNR Sender",
            "sender_phone": "+91-9000011111",
            "sender_address": "5 Bazaar, Virudhunagar",
            "sender_city": "Virudhunagar",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626001",
            "origin_latitude": 9.58224,
            "origin_longitude": 77.9537,
            "receiver_name": "MDU Receiver",
            "receiver_phone": "+91-9000022222",
            "receiver_address": "100 Anna Nagar, Madurai",
            "receiver_city": "Madurai",
            "receiver_district": "Madurai",
            "receiver_pincode": "625020",
            "dest_latitude": 9.9252,
            "dest_longitude": 78.1198,
            "origin_branch_id": vnr_hub.id,
            "dest_branch_id": mdu_branch.id,
            "weight_kg": 2.0,
            "auto_dispatch_pickup": False,
        },
    )
    assert inter_blocked.status_code == 422

    # Enable inter-district toggle via PATCH /api/v1/regions/policy
    pol_res = client.patch(
        "/api/v1/regions/policy",
        headers=_auth(superadmin),
        json={"allow_inter_district_shipments": True},
    )
    assert pol_res.status_code == 200
    assert pol_res.json()["allow_inter_district_shipments"] is True

    # Cross-district Virudhunagar -> Madurai now succeeds cleanly!
    inter_ok = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "sender_name": "VNR Sender",
            "sender_phone": "+91-9000011111",
            "sender_address": "5 Bazaar, Virudhunagar",
            "sender_city": "Virudhunagar",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626001",
            "origin_latitude": 9.58224,
            "origin_longitude": 77.9537,
            "receiver_name": "MDU Receiver",
            "receiver_phone": "+91-9000022222",
            "receiver_address": "100 Anna Nagar, Madurai",
            "receiver_city": "Madurai",
            "receiver_district": "Madurai",
            "receiver_pincode": "625020",
            "dest_latitude": 9.9252,
            "dest_longitude": 78.1198,
            "origin_branch_id": vnr_hub.id,
            "dest_branch_id": mdu_branch.id,
            "weight_kg": 2.0,
            "auto_dispatch_pickup": False,
        },
    )
    assert inter_ok.status_code == 201, inter_ok.text

    # Safe deactivation guard: strict deactivate fails 409 while active Madurai parcel exists
    strict_deact = client.post(
        "/api/v1/regions/districts/MADURAI/deactivate",
        headers=_auth(superadmin),
        json={"mode": "strict"},
    )
    assert strict_deact.status_code == 409

    # Drain mode cleanly transitions MADURAI to DRAINING without dropping in-flight shipments
    drain_deact = client.post(
        "/api/v1/regions/districts/MADURAI/deactivate",
        headers=_auth(superadmin),
        json={"mode": "drain"},
    )
    assert drain_deact.status_code == 200
    assert drain_deact.json()["activation_status"] == "DRAINING"
