"""Tests for secure pickup arrival, QR gate, explicit pickup confirmation, automatic destination selection (Scenarios A/B/C/D), dynamic rerouting & exceptions."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from unittest.mock import patch
import uuid

from app.core.security import create_access_token, get_password_hash
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchPolicy
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import AgentPresence
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    RouteObjective,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, OperationalException
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteRevision, RouteStop
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services import route_deviation_service


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _seed_env(db, *, allow_direct: bool = False):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"TN Carrier {uid}",
        code=f"TNC-{uid}",
        contact_email=f"ops_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    other_org = Organization(
        name=f"Rival Carrier {uid}",
        code=f"RIV-{uid}",
        contact_email=f"riv_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db.add_all([org, other_org])
    db.flush()

    br_origin = Branch(
        organization_id=org.id,
        branch_code=f"MDU-{uid}",
        branch_name=f"Madurai West Branch {uid}",
        address="10 West Tower Rd",
        pincode="625001",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"mdu_{uid.lower()}@logiflows.in",
        contact_phone="9840100001",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    br_dest = Branch(
        organization_id=org.id,
        branch_code=f"CJB-{uid}",
        branch_name=f"Coimbatore Gandhipuram {uid}",
        address="25 Cross Cut Rd",
        pincode="641012",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        country="India",
        contact_email=f"cjb_{uid.lower()}@logiflows.in",
        contact_phone="9840200002",
        latitude=11.0168,
        longitude=76.9558,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db.add_all([br_origin, br_dest])
    db.flush()

    pol = DispatchPolicy(
        organization_id=org.id,
        auto_dispatch_enabled=False,
        allow_direct_delivery=allow_direct,
    )
    db.add(pol)

    customer = User(
        email=f"cust_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Karthik Customer",
        phone="9840111222",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    mgr = User(
        email=f"mgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Madurai Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br_origin.id,
        is_active=True,
    )
    agent1 = User(
        email=f"ag1_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Primary Agent",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_origin.id,
        licensed_vehicle_types="BIKE,VAN",
        is_active=True,
    )
    agent2 = User(
        email=f"ag2_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Unassigned Agent",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_origin.id,
        is_active=True,
    )
    rival_agent = User(
        email=f"riv_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Rival Agent",
        role=UserRole.DELIVERY_AGENT,
        organization_id=other_org.id,
        is_active=True,
    )
    db.add_all([customer, mgr, agent1, agent2, rival_agent])
    db.flush()

    veh = Vehicle(
        organization_id=org.id,
        branch_id=br_origin.id,
        vehicle_number=f"TN59-NAV-{uid[:4]}",
        vehicle_type=VehicleType.BIKE,
        max_weight_kg=50.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=agent1.id,
        is_active=True,
    )
    db.add(veh)
    db.flush()

    db.add(
        AgentPresence(
            organization_id=org.id,
            user_id=agent1.id,
            branch_id=br_origin.id,
            vehicle_id=veh.id,
            is_online=True,
            is_available=True,
            availability_state="AVAILABLE",
            current_latitude=9.9210,
            current_longitude=78.1150,
            gps_accuracy_m=10.0,
            active_task_count=0,
            max_concurrent_tasks=5,
        )
    )
    db.commit()
    return {
        "org": org,
        "br_origin": br_origin,
        "br_dest": br_dest,
        "customer": customer,
        "mgr": mgr,
        "agent1": agent1,
        "agent2": agent2,
        "rival_agent": rival_agent,
        "veh": veh,
    }


def _book_parcel(client, customer, orig_id, dest_id, *, same_city=True, service="EXPRESS", direct_req=False):
    r_city = "Madurai" if same_city else "Coimbatore"
    r_dist = "Madurai" if same_city else "Coimbatore"
    r_pin = "625020" if same_city else "641004"
    r_lat, r_lng = (9.9390, 78.1450) if same_city else (11.0285, 77.0245)
    res = client.post(
        "/api/v1/parcels",
        headers=_auth(customer),
        json={
            "origin_branch_id": orig_id,
            "dest_branch_id": dest_id,
            "sender_name": "Sender Textiles",
            "sender_phone": "9840122222",
            "sender_address": "14 West Tower Street",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "origin_latitude": 9.9255,
            "origin_longitude": 78.1201,
            "receiver_name": "Receiver Lakshmi",
            "receiver_phone": "9840988888",
            "receiver_address": "77 KK Nagar Main",
            "receiver_city": r_city,
            "receiver_district": r_dist,
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": r_pin,
            "dest_latitude": r_lat,
            "dest_longitude": r_lng,
            "location_confirmed": True,
            "direct_delivery_requested": direct_req,
            "weight_kg": 3.0,
            "length_cm": 20,
            "width_cm": 15,
            "height_cm": 10,
            "service_type": service,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_scenario_a_staged_pickup_destination_navigation_and_security_guards(db_session, client):
    """Verify full Scenario A flow, mandatory QR gate, duplicate pickup rejection, and post-pickup cancel block."""
    env = _seed_env(db_session, allow_direct=False)
    # Book same-city parcel WITHOUT direct delivery policy: must still resolve Origin Branch!
    p = _book_parcel(client, env["customer"], env["br_origin"].id, env["br_origin"].id, same_city=True, direct_req=True)
    tn = p["tracking_number"]
    pid = p["id"]
    assert p["direct_delivery_authorized"] is False  # same-city alone never bypasses branch

    asn = client.post(
        "/api/v1/assignments",
        headers=_auth(env["mgr"]),
        json={"parcel_id": pid, "employee_id": env["agent1"].id, "vehicle_id": env["veh"].id, "assignment_type": "PICKUP"},
    )
    assert asn.status_code == 201

    # Step 1: ASSIGNED -> Start Navigation to Sender
    na0 = client.get(f"/api/v1/lifecycle/parcels/{tn}/next-action", headers=_auth(env["agent1"])).json()
    assert na0["action_code"] == "START_NAVIGATION_TO_SENDER"
    assert na0["workflow_stage"] == "ASSIGNED"

    # Cross-company agent & unassigned agent blocked
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
        headers=_auth(env["agent2"]),
        json={"qr_payload": tn},
    ).status_code == 403
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
        headers=_auth(env["rival_agent"]),
        json={"qr_payload": tn},
    ).status_code == 404

    nav = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-pickup-navigation",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9210, "longitude": 78.1150},
    )
    assert nav.status_code == 200
    assert nav.json()["workflow_stage"] == "EN_ROUTE_TO_PICKUP"
    assert nav.json()["active_route"]["steps"]
    assert nav.json()["active_route"]["live_traffic_aware"] is False

    # Step 2: Arrival confirmation preserves pre-pickup state
    arr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup-arrival",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9254, "longitude": 78.1200, "accuracy_m": 12.0},
    )
    assert arr.status_code == 200
    assert arr.json()["workflow_stage"] == "ARRIVED_AT_PICKUP"
    assert arr.json()["qr_scanning_enabled"] is True
    assert db_session.query(Parcel).filter(Parcel.id == pid).first().delivery_status == ParcelStatus.PICKUP_SCHEDULED

    # Mandatory QR gate: cannot skip QR scan!
    skip_qr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"confirmed_acknowledgment": True},
    )
    assert skip_qr.status_code == 400

    # Incorrect QR rejected cleanly
    bad_qr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
        headers=_auth(env["agent1"]),
        json={"qr_payload": "LF-2026-WRONG"},
    )
    assert bad_qr.status_code == 400

    # Step 3: Valid QR scan unlocks confirmation summary
    ok_qr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn, "latitude": 9.9255, "longitude": 78.1201},
    )
    assert ok_qr.status_code == 200
    assert ok_qr.json()["verified"] is True
    assert "physically collected" in ok_qr.json()["confirmation_statement"]

    # Delivery agent CANNOT self-authorize direct branch bypass
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/authorize-direct-delivery",
        headers=_auth(env["agent1"]),
        json={"authorize": True},
    ).status_code == 403

    # Step 4: Physical pickup confirmation -> PICKED_UP + READY_FOR_TRANSPORT (not IN_TRANSIT yet!)
    pk = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn, "latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    )
    assert pk.status_code == 200
    assert pk.json()["parcel_status"] == "PICKED_UP"
    assert pk.json()["workflow_stage"] == "READY_FOR_TRANSPORT"
    assert pk.json()["next_destination"]["next_destination_type"] == "ORIGIN_BRANCH"
    assert pk.json()["next_destination"]["branch_name"] == env["br_origin"].branch_name

    # Duplicate pickup confirmation MUST be rejected (409)
    dup = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn, "confirmed_acknowledgment": True},
    )
    assert dup.status_code == 409

    # Post-pickup booking cancellation MUST be rejected (409) to protect physical custody
    bad_cancel = client.post(
        f"/api/v1/parcels/{tn}/cancel",
        headers=_auth(env["customer"]),
        json={"cancellation_reason": "Changed mind after collection"},
    )
    assert bad_cancel.status_code == 409

    # Step 5: Explicit Start Delivery to Branch -> creates IN_PROGRESS nav route
    st_tr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    )
    assert st_tr.status_code == 200
    assert st_tr.json()["workflow_stage"] == "IN_TRANSIT_TO_BRANCH"
    assert st_tr.json()["active_route"]["stops"][0]["location_name"] == env["br_origin"].branch_name

    # Step 6: Branch arrival -> parcel still PICKED_UP until two-party handover confirmation
    br_arr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-branch-arrival",
        headers=_auth(env["agent1"]),
        json={"latitude": env["br_origin"].latitude, "longitude": env["br_origin"].longitude},
    )
    assert br_arr.status_code == 200
    assert br_arr.json()["workflow_stage"] == "ARRIVED_AT_BRANCH"
    assert db_session.query(Parcel).filter(Parcel.id == pid).first().delivery_status == ParcelStatus.PICKED_UP

    # Step 7: Handover initiated -> self-confirm blocked (403) -> manager confirms -> AT_ORIGIN_BRANCH
    ho = client.post(
        "/api/v1/lifecycle/handovers/initiate",
        headers=_auth(env["agent1"]),
        json={"tracking_number": tn, "handover_type": "PICKUP_TO_ORIGIN_BRANCH", "qr_payload": tn},
    ).json()
    assert client.post(
        f"/api/v1/lifecycle/handovers/{ho['handover_id']}/confirm",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn},
    ).status_code == 403

    ho_ok = client.post(
        f"/api/v1/lifecycle/handovers/{ho['handover_id']}/confirm",
        headers=_auth(env["mgr"]),
        json={"qr_payload": tn},
    )
    assert ho_ok.status_code == 200
    assert ho_ok.json()["new_parcel_status"] == "AT_ORIGIN_BRANCH"


def test_scenario_b_authorized_direct_delivery_and_receiver_otp_pod(db_session, client):
    """Verify Scenario B (Sender -> Receiver direct delivery when policy + plan authorize) and OTP+Signature POD."""
    env = _seed_env(db_session, allow_direct=True)
    p = _book_parcel(client, env["customer"], env["br_origin"].id, env["br_origin"].id, same_city=True, service="SAME_DAY", direct_req=True)
    tn = p["tracking_number"]
    assert p["direct_delivery_authorized"] is True

    client.post(
        "/api/v1/assignments",
        headers=_auth(env["mgr"]),
        json={"parcel_id": p["id"], "employee_id": env["agent1"].id, "vehicle_id": env["veh"].id, "assignment_type": "PICKUP"},
    )
    pk = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn, "latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    )
    assert pk.status_code == 200
    assert pk.json()["next_destination"]["next_destination_type"] == "RECEIVER"

    tr = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    )
    assert tr.status_code == 200
    assert tr.json()["parcel_status"] == "OUT_FOR_DELIVERY"

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-receiver-arrival",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9390, "longitude": 78.1450},
    ).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-delivery-qr",
        headers=_auth(env["agent1"]),
        json={"qr_payload": tn},
    ).status_code == 200

    init_res = client.post(f"/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation", headers=_auth(env["agent1"]))
    assert init_res.status_code == 200
    token = init_res.json()["session_token"]

    otp_rec = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == p["id"], NotificationRecord.category == "DELIVERY_OTP")
        .order_by(NotificationRecord.id.desc())
        .first()
    )
    valid_otp = re.search(r"OTP is (\d{6})", otp_rec.message_body).group(1)

    done = client.post(
        f"/api/v1/confirm-delivery/{token}/verify-and-complete",
        json={
            "otp_code": valid_otp,
            "recipient_name": "Receiver Lakshmi",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert done.status_code == 200
    assert done.json()["parcel_status"] == "DELIVERED"

    # Once delivered, public tracking stops sharing active driver route live ETA
    pub = client.get(f"/api/v1/tracking/public/{tn}").json()
    assert pub["status"] == "DELIVERED"
    assert pub["driver_first_name"] is None


def test_scenario_d_multi_parcel_pickup_reroute_and_exception_recovery(db_session, client):
    """Verify multi-parcel consolidated pickup guidance, dynamic rerouting preservation, and failure recovery."""
    env = _seed_env(db_session, allow_direct=False)
    p1 = _book_parcel(client, env["customer"], env["br_origin"].id, env["br_dest"].id, same_city=False)
    p2 = _book_parcel(client, env["customer"], env["br_origin"].id, env["br_dest"].id, same_city=False)

    for p in (p1, p2):
        assert client.post(
            "/api/v1/assignments",
            headers=_auth(env["mgr"]),
            json={"parcel_id": p["id"], "employee_id": env["agent1"].id, "assignment_type": "PICKUP"},
        ).status_code == 201

    opt = client.post(
        "/api/v1/lifecycle/agents/me/optimize-pickups",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9210, "longitude": 78.1150, "objective": "FASTEST"},
    )
    assert opt.status_code == 200
    assert opt.json()["pending_pickup_count"] == 2

    # Confirm parcel 1 -> multi-pickup still sees parcel 2 pending
    assert client.post(
        f"/api/v1/lifecycle/parcels/{p1['tracking_number']}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"qr_payload": p1["tracking_number"], "latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    ).status_code == 200

    na_between = client.get(f"/api/v1/lifecycle/parcels/{p1['tracking_number']}/next-action", headers=_auth(env["agent1"])).json()
    assert na_between["action_code"] == "NAVIGATE_TO_NEXT_PICKUP"
    assert na_between["multi_parcel_pickup"]["additional_pending_pickups_count"] == 1

    # Confirm parcel 2 -> start transportation -> test dynamic reroute & failure resilience
    assert client.post(
        f"/api/v1/lifecycle/parcels/{p2['tracking_number']}/confirm-pickup",
        headers=_auth(env["agent1"]),
        json={"qr_payload": p2["tracking_number"], "latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    ).status_code == 200

    tr = client.post(
        f"/api/v1/lifecycle/parcels/{p2['tracking_number']}/start-transportation",
        headers=_auth(env["agent1"]),
        json={"latitude": 9.9300, "longitude": 78.1250, "confirmed_acknowledgment": True},
    ).json()
    route_id = tr["active_route"]["route_id"]

    # Feed 3 consecutive off-route GPS observations -> auto reroutes while preserving destination stop!
    for idx in range(3):
        route_obj = db_session.query(DeliveryRoute).filter(DeliveryRoute.id == route_id).first()
        res = route_deviation_service.evaluate_deviation_and_maybe_reroute(
            db_session,
            route_obj,
            lat=9.9650 + idx * 0.002,
            lng=78.1650 + idx * 0.002,
            accuracy_m=10.0,
            polyline=[[9.9300, 78.1250], [9.9252, 78.1198]],
            auto_reroute=True,
        )
    assert res["reroute_triggered"] is True
    db_session.flush()
    assert db_session.query(RouteRevision).filter(RouteRevision.route_id == route_id).count() >= 1
    route_after = db_session.query(DeliveryRoute).filter(DeliveryRoute.id == route_id).first()
    assert route_after.stops[0].location_name == env["br_origin"].branch_name

    # When routing engine fails temporarily, valid existing geometry is preserved cleanly
    prev_geom = route_after.route_geometry
    with patch("app.services.route_deviation_service.RoutingEngine.compute_route", side_effect=RuntimeError("OSRM down")):
        ok_rr, msg_rr = route_deviation_service.execute_dynamic_reroute(
            db_session, route_after, origin_lat=9.94, origin_lng=78.13, reason="Simulated failure", provider="osrm"
        )
    assert ok_rr is False
    assert msg_rr == "ROUTING_PROVIDER_UNAVAILABLE"
    assert route_after.route_geometry == prev_geom

    # Report operational exception -> preserves parcel status PICKED_UP & deduplicates manager alerts
    exc1 = client.post(
        f"/api/v1/lifecycle/parcels/{p2['tracking_number']}/report-exception",
        headers=_auth(env["agent1"]),
        json={"exception_type": "ROUTE_CALCULATION_FAILURE", "description": "Temporary bypass road closed"},
    )
    assert exc1.status_code == 200
    assert exc1.json()["parcel_status_preserved"] == "PICKED_UP"
    exc2 = client.post(
        f"/api/v1/lifecycle/parcels/{p2['tracking_number']}/report-exception",
        headers=_auth(env["agent1"]),
        json={"exception_type": "ROUTE_CALCULATION_FAILURE", "description": "Duplicate retry report"},
    )
    assert exc2.status_code == 200
    assert exc2.json()["deduplicated"] is True
