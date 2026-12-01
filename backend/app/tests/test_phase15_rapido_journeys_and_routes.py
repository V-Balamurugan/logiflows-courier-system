"""Comprehensive unit, integration, concurrency, privacy, case-study, and benchmark tests for Phase 15 Route Optimization."""
from datetime import datetime, timedelta, timezone
import json

from app.core.security import create_access_token, get_password_hash
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence, AssignmentOffer, DeliveryAttempt, GeofenceEvent, PickupRequest, ServiceArea, ShipmentJourney
from app.models.enums import OperatingStatus, ParcelStatus, ServiceType, UserRole, VehicleStatus, VehicleType
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.journey_service import JourneyService
from app.services.location_service import TamilNaduLocationService
from app.services.madurai_chennai_case_study import run_madurai_chennai_case_study, run_phase15_workload_benchmarks
from app.services.pickup_assignment_service import PickupAssignmentService
from app.services.routing.alternatives import compute_alternative_road_routes
from app.services.service_area_service import ServiceAreaService


def _auth_header(user: User) -> dict:
    token = create_access_token(subject=user.id, role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _build_isolated_tn_env(db_session, prefix: str):
    org = Organization(
        name=f"{prefix} Courier TN",
        code=f"ORG-{prefix}",
        contact_email=f"{prefix.lower()}@logiflows.in",
        contact_phone="+91-9000010000",
        address="Chennai, Tamil Nadu",
        is_active=True,
    )
    db_session.add(org)
    db_session.flush()

    mdu_hub = Branch(
        organization_id=org.id,
        branch_code=f"{prefix}-MDU-HUB",
        branch_name=f"{prefix} Madurai Hub",
        is_hub=True,
        handling_capacity_kg=8000.0,
        operating_hours="00:00-23:59",
        address="Mattuthavani, Madurai",
        pincode="625007",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="mdu@tn.in",
        contact_phone="+91-9000010001",
        latitude=9.9482,
        longitude=78.1565,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    chn_hub = Branch(
        organization_id=org.id,
        branch_code=f"{prefix}-CHN-HUB",
        branch_name=f"{prefix} Chennai Hub",
        is_hub=True,
        handling_capacity_kg=10000.0,
        operating_hours="00:00-23:59",
        address="Guindy, Chennai",
        pincode="600032",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email="chn@tn.in",
        contact_phone="+91-9000010002",
        latitude=13.0067,
        longitude=80.2206,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([mdu_hub, chn_hub])
    db_session.flush()

    mdu_branch = Branch(
        organization_id=org.id,
        branch_code=f"{prefix}-MDU-ANN",
        branch_name=f"{prefix} Anna Nagar Branch",
        is_hub=False,
        parent_hub_id=mdu_hub.id,
        handling_capacity_kg=3000.0,
        operating_hours="00:00-23:59",
        address="Anna Nagar, Madurai",
        pincode="625020",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="anna@tn.in",
        contact_phone="+91-9000010003",
        latitude=9.9235,
        longitude=78.1480,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    chn_branch = Branch(
        organization_id=org.id,
        branch_code=f"{prefix}-CHN-VEL",
        branch_name=f"{prefix} Velachery Branch",
        is_hub=False,
        parent_hub_id=chn_hub.id,
        handling_capacity_kg=3500.0,
        operating_hours="00:00-23:59",
        address="Velachery, Chennai",
        pincode="600042",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email="vel@tn.in",
        contact_phone="+91-9000010004",
        latitude=12.9815,
        longitude=80.2209,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([mdu_branch, chn_branch])
    db_session.flush()

    mgr = User(
        email=f"{prefix.lower()}_mgr@logiflows.in",
        hashed_password=get_password_hash("TestPass@123"),
        full_name=f"{prefix} Branch Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=mdu_branch.id,
        is_active=True,
    )
    a1 = User(
        email=f"{prefix.lower()}_a1@logiflows.in",
        hashed_password=get_password_hash("TestPass@123"),
        full_name=f"{prefix} Agent Near",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=mdu_branch.id,
        is_active=True,
    )
    a2 = User(
        email=f"{prefix.lower()}_a2@logiflows.in",
        hashed_password=get_password_hash("TestPass@123"),
        full_name=f"{prefix} Agent Second",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=mdu_branch.id,
        is_active=True,
    )
    cust = User(
        email=f"{prefix.lower()}_cust@logiflows.in",
        hashed_password=get_password_hash("TestPass@123"),
        full_name=f"{prefix} Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db_session.add_all([mgr, a1, a2, cust])
    db_session.flush()

    v1 = Vehicle(
        organization_id=org.id,
        branch_id=mdu_branch.id,
        assigned_employee_id=a1.id,
        vehicle_number=f"TN58{prefix[:4].upper()}11",
        vehicle_type=VehicleType.BIKE,
        max_weight_kg=30.0,
        status=VehicleStatus.AVAILABLE,
        is_active=True,
    )
    v2 = Vehicle(
        organization_id=org.id,
        branch_id=mdu_branch.id,
        assigned_employee_id=a2.id,
        vehicle_number=f"TN58{prefix[:4].upper()}22",
        vehicle_type=VehicleType.SCOOTER,
        max_weight_kg=35.0,
        status=VehicleStatus.AVAILABLE,
        is_active=True,
    )
    db_session.add_all([v1, v2])
    db_session.commit()
    return org, mdu_hub, chn_hub, mdu_branch, chn_branch, mgr, a1, a2, cust, v1, v2


def test_tn_geocoding_reverse_geocode_and_boundary_guard(client, superadmin_headers):
    # Forward geocode Anna Nagar Madurai & Velachery Chennai
    g1 = client.post(
        "/api/v1/locations/geocode",
        headers=superadmin_headers,
        json={"address": "24 80 Feet Road, Anna Nagar", "city": "Madurai", "pincode": "625020"},
    )
    assert g1.status_code == 200
    assert g1.json()["inside_tamil_nadu"] is True
    assert g1.json()["district"] == "Madurai"
    assert g1.json()["confidence"] >= 0.85

    # Out-of-Tamil Nadu rejection
    g_out = client.post(
        "/api/v1/locations/geocode",
        headers=superadmin_headers,
        json={"address": "MG Road", "city": "Bangalore", "pincode": "560001"},
    )
    assert g_out.status_code == 200
    assert g_out.json()["inside_tamil_nadu"] is False
    assert g_out.json()["requires_confirmation"] is True

    # Reverse geocode inside TN and outside TN
    rg_in = client.post(
        "/api/v1/locations/reverse-geocode",
        headers=superadmin_headers,
        json={"latitude": 12.9791, "longitude": 80.2185},
    )
    assert rg_in.status_code == 200
    assert rg_in.json()["inside_tamil_nadu"] is True
    assert rg_in.json()["district"] == "Chennai"

    rg_out = TamilNaduLocationService.reverse_geocode(19.0760, 72.8777)
    assert rg_out["inside_tamil_nadu"] is False
    assert rg_out["requires_confirmation"] is True


def test_38_districts_service_areas_and_nearest_branch_fallback(client, db_session):
    org, _, _, mdu_branch, _, mgr, _, _, _, _, _ = _build_isolated_tn_env(db_session, "SA38")
    res = client.get(f"/api/v1/branches/service-areas?organization_id={org.id}", headers=_auth_header(mgr))
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 38

    # Create a closer INACTIVE/maintenance branch near Anna Nagar Madurai -> selector MUST skip it!
    closed_branch = Branch(
        organization_id=org.id,
        branch_code="SA38-INACTIVE",
        branch_name="Closer Closed Branch",
        is_hub=False,
        handling_capacity_kg=1000.0,
        address="Anna Nagar Center, Madurai",
        pincode="625020",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="closed@tn.in",
        contact_phone="+91-9000010099",
        latitude=9.9219,
        longitude=78.1449,
        operating_status=OperatingStatus.INACTIVE,
        is_active=True,
    )
    db_session.add(closed_branch)
    db_session.commit()

    nearest = client.post(
        "/api/v1/branches/nearest",
        headers=_auth_header(mgr),
        json={
            "organization_id": org.id,
            "sender_lat": 9.9219,
            "sender_lng": 78.1449,
            "pincode": "625020",
            "district": "Madurai",
        },
    )
    assert nearest.status_code == 200
    assert nearest.json()["selected_branch_id"] == mdu_branch.id
    assert "Bypassed closer branch" in nearest.json()["selection_reason"]

    # Disable ServiceArea cleanly if no fallback hub exists -> 409 conflict
    nilgiris_sa = (
        db_session.query(ServiceArea)
        .filter(ServiceArea.organization_id == org.id, ServiceArea.district == "Nilgiris")
        .first()
    )
    nilgiris_sa.is_serviceable = False
    nilgiris_sa.fallback_hub_id = None
    nilgiris_sa.unavailable_reason = "Hill landslide weather suspension"
    db_session.commit()

    unserv = client.post(
        "/api/v1/branches/nearest",
        headers=_auth_header(mgr),
        json={
            "organization_id": org.id,
            "sender_lat": 11.4102,
            "sender_lng": 76.7069,
            "district": "Nilgiris",
        },
    )
    assert unserv.status_code == 409
    assert "landslide" in unserv.json()["detail"].lower()


def test_alternative_routes_genuine_diversity_and_no_invented_short_routes(client, superadmin_headers):
    # Long inter-city corridor: Madurai -> Chennai yields 2-3 genuinely diverse highway alternatives with blue/gray distinction
    res = client.post(
        "/api/v1/routes/alternatives",
        headers=superadmin_headers,
        json={
            "source_lat": 9.9219,
            "source_lng": 78.1449,
            "dest_lat": 12.9791,
            "dest_lng": 80.2185,
            "vehicle_type": "TRUCK",
            "provider": "local",
            "max_alternatives": 3,
        },
    )
    assert res.status_code == 200
    alts = res.json()["alternatives"]
    assert 2 <= len(alts) <= 3
    assert alts[0]["stroke_color"] == "#2563EB"
    assert alts[0]["is_selected"] is True
    assert alts[1]["stroke_color"] == "#64748B"
    assert alts[0]["estimated_fuel_liters"] > 0
    assert alts[0]["estimated_fuel_cost_inr"] > 0

    # Short 2 km urban hop: never fabricates fake 3rd routes
    short = compute_alternative_road_routes(9.9219, 78.1449, 9.9320, 78.1510, provider="local", max_alternatives=3)
    assert short["alternatives_count"] == 1


def test_rapido_cascade_concurrency_lock_privacy_and_geofence_autoswitch(client, db_session):
    org, _, _, mdu_branch, chn_branch, mgr, a1, a2, cust, v1, v2 = _build_isolated_tn_env(db_session, "RAP1")

    # Agent 1 (online, closer at ~0.3 km) & Agent 2 (online, ~3 km)
    client.post(
        "/api/v1/agents/availability",
        headers=_auth_header(a1),
        json={"is_online": True, "is_available": True, "latitude": 9.9235, "longitude": 78.1465},
    )
    client.post(
        "/api/v1/agents/availability",
        headers=_auth_header(a2),
        json={"is_online": True, "is_available": True, "latitude": 9.9140, "longitude": 78.1180},
    )

    # Book doorstep shipment from customer account
    book = client.post(
        "/api/v1/bookings",
        headers=_auth_header(cust),
        json={
            "organization_id": org.id,
            "sender_name": "Kaveri Silks",
            "sender_phone": "9842177777",
            "sender_address": "18 East Main Road, Anna Nagar, Madurai",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_pincode": "625020",
            "origin_latitude": 9.9219,
            "origin_longitude": 78.1449,
            "receiver_name": "Marina Traders",
            "receiver_phone": "9840288888",
            "receiver_address": "88 Velachery Main Road, Chennai",
            "receiver_city": "Chennai",
            "receiver_district": "Chennai",
            "receiver_pincode": "600042",
            "dest_latitude": 12.9791,
            "dest_longitude": 80.2185,
            "weight_kg": 2.5,
            "service_type": "EXPRESS",
        },
    )
    assert book.status_code == 201
    bdata = book.json()
    tracking = bdata["tracking_number"]
    offer_id = bdata["pickup_dispatch"]["offer_id"]
    assert offer_id is not None

    # Agent 1 checks incoming offers -> STRICT PII MASKING while OFFERED
    offers_a1 = client.get("/api/v1/agents/offers", headers=_auth_header(a1)).json()["offers"]
    assert len(offers_a1) == 1
    assert offers_a1[0]["pii_masked"] is True
    assert "7777" not in (offers_a1[0]["sender_phone"] or "9842177777") or "*" in offers_a1[0]["sender_phone"]

    # Agent 1 rejects -> cascades automatically to Agent 2
    rej = client.post(
        f"/api/v1/pickups/offers/{offer_id}/reject",
        headers=_auth_header(a1),
        json={"reason": "Vehicle tire check"},
    )
    assert rej.status_code == 200
    next_offer_id = rej.json()["next_offer_id"]
    assert next_offer_id is not None

    # Agent 2 accepts -> unlocks full sender PII
    acc = client.post(f"/api/v1/pickups/offers/{next_offer_id}/accept", headers=_auth_header(a2))
    assert acc.status_code == 200
    assert acc.json()["offer"]["pii_masked"] is False
    assert acc.json()["offer"]["sender_phone"] == "9842177777"

    # Double-accept conflict guard (409)
    dup_acc = client.post(f"/api/v1/pickups/offers/{next_offer_id}/accept", headers=_auth_header(a2))
    assert dup_acc.status_code == 409

    # Geofence rejection if agent is 5 km away (>75m)
    far_arrive = client.post(
        f"/api/v1/pickups/offers/{next_offer_id}/arrive",
        headers=_auth_header(a2),
        json={"latitude": 9.9550, "longitude": 78.1700},
    )
    assert far_arrive.status_code == 409
    assert "75m" in far_arrive.json()["detail"]

    # Arrive within 75m geofence -> allowed
    ok_arrive = client.post(
        f"/api/v1/pickups/offers/{next_offer_id}/arrive",
        headers=_auth_header(a2),
        json={"latitude": 9.9220, "longitude": 78.1450},
    )
    assert ok_arrive.status_code == 200
    assert ok_arrive.json()["geofence_verified"] is True

    # Verify QR/Tracking -> auto-switches navigation destination to Origin Branch
    pick = client.post(
        f"/api/v1/pickups/offers/{next_offer_id}/verify-pickup",
        headers=_auth_header(a2),
        json={
            "scanned_code": tracking,
            "actual_weight_kg": 2.5,
            "latitude": 9.9220,
            "longitude": 78.1450,
        },
    )
    assert pick.status_code == 200
    assert pick.json()["destination_switched"] is True
    assert pick.json()["next_destination"]["dest_branch_id"] == mdu_branch.id

    # Handover at origin branch -> releases agent capacity
    hand = client.post(
        f"/api/v1/pickups/offers/{next_offer_id}/handover-branch",
        headers=_auth_header(mgr),
        json={"latitude": mdu_branch.latitude, "longitude": mdu_branch.longitude},
    )
    assert hand.status_code == 200
    assert hand.json()["agent_capacity_released"] is True
    a2_pres = db_session.query(AgentPresence).filter(AgentPresence.user_id == a2.id).first()
    assert a2_pres.active_task_count == 0

    # Public tracking endpoint preserves privacy (no internal driver names or phones)
    pub_j = client.get(f"/api/v1/tracking/public/{tracking}/journey")
    assert pub_j.status_code == 200
    pub_text = json.dumps(pub_j.json())
    assert "9842177777" not in pub_text
    assert "Agent Second" not in pub_text


def test_direct_local_hub_bypass_and_dedicated_auto_accept(client, db_session):
    org, _, _, mdu_branch, _, mgr, a1, _, cust, _, _ = _build_isolated_tn_env(db_session, "BYP1")
    client.post(
        "/api/v1/agents/availability",
        headers=_auth_header(a1),
        json={"is_online": True, "is_available": True, "auto_accept_dedicated": True, "latitude": 9.9235, "longitude": 78.1465},
    )

    book = client.post(
        "/api/v1/bookings",
        headers=_auth_header(cust),
        json={
            "organization_id": org.id,
            "origin_branch_id": mdu_branch.id,
            "dest_branch_id": mdu_branch.id,
            "sender_name": "Local Shop",
            "sender_phone": "9842101111",
            "sender_address": "12 Anna Nagar East, Madurai",
            "sender_city": "Madurai",
            "sender_pincode": "625020",
            "origin_latitude": 9.9219,
            "origin_longitude": 78.1449,
            "receiver_name": "Local Buyer",
            "receiver_phone": "9842102222",
            "receiver_address": "45 KK Nagar Main Road, Madurai",
            "receiver_city": "Madurai",
            "receiver_pincode": "625020",
            "dest_latitude": 9.9281,
            "dest_longitude": 78.1476,
            "weight_kg": 1.0,
            "service_type": "SAME_DAY",
        },
    )
    assert book.status_code == 201
    bdata = book.json()
    assert bdata["journey"]["bypass_hub"] is True
    leg_types = [l["leg_type"] for l in bdata["journey"]["legs"]]
    assert "HUB_TO_HUB" not in leg_types
    # Dedicated fleet auto-accepted immediately!
    assert bdata["pickup_dispatch"]["status"] == "ACCEPTED"


def test_timeout_escalation_and_manual_dispatcher_override(client, db_session):
    org, _, _, mdu_branch, chn_branch, mgr, a1, _, cust, _, _ = _build_isolated_tn_env(db_session, "ESC1")
    # All agents offline -> immediate escalation to dispatcher
    book = client.post(
        "/api/v1/bookings",
        headers=_auth_header(cust),
        json={
            "organization_id": org.id,
            "origin_branch_id": mdu_branch.id,
            "dest_branch_id": chn_branch.id,
            "sender_name": "NoAgent Sender",
            "sender_phone": "9842103333",
            "sender_address": "7 Bypass Road, Madurai",
            "sender_city": "Madurai",
            "sender_pincode": "625010",
            "origin_latitude": 9.9200,
            "origin_longitude": 78.1100,
            "receiver_name": "Chennai Receiver",
            "receiver_phone": "9840204444",
            "receiver_address": "90 Velachery Main Rd, Chennai",
            "receiver_city": "Chennai",
            "receiver_pincode": "600042",
            "dest_latitude": 12.9791,
            "dest_longitude": 80.2185,
            "weight_kg": 1.5,
        },
    )
    assert book.status_code == 201
    pr_id = book.json()["pickup_dispatch"]["pickup_request_id"]
    assert book.json()["pickup_dispatch"]["escalated"] is True

    esc_list = client.get("/api/v1/pickups/escalations", headers=_auth_header(mgr)).json()["escalations"]
    assert any(e["pickup_request_id"] == pr_id for e in esc_list)

    # Dispatcher assigns Agent 1 manually
    man = client.post(
        f"/api/v1/pickups/{pr_id}/manual-assign",
        headers=_auth_header(mgr),
        json={"agent_id": a1.id, "reason": "Dedicated escalation rescue"},
    )
    assert man.status_code == 200
    assert man.json()["pickup_status"] == "ACCEPTED"


def test_madurai_chennai_full_case_study_and_benchmarks(db_session):
    summary = run_madurai_chennai_case_study(db_session)
    assert summary["service_areas_count"] == 38
    assert summary["destination_switched"] is True
    assert summary["handover_capacity_released"] is True
    assert summary["final_parcel_status"] == "DELIVERED"
    assert summary["journey_status"] == "COMPLETED"
    assert summary["all_legs_completed"] is True
    assert "HUB_TO_HUB" in summary["leg_types"]

    benchmarks = run_phase15_workload_benchmarks((10, 50, 100, 500, 1000))
    assert len(benchmarks) == 5
    for row in benchmarks:
        assert row["elapsed_ms"] < 2000.0
        assert row["routes_per_sec"] > 0
