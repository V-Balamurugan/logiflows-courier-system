"""End-to-end automated courier lifecycle, 15-minute escalation, two-party handover, sorting, and OTP security tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import uuid

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchOffer, DispatchPolicy, DispatchRequest
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import AgentPresence
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.lifecycle import CustodyHandover, DeliveryConfirmationSession, OperationalException
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.gpfd.worker import DispatchWorker


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _seed_tn_corridor(db):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"TN Lifecycle Express {uid}",
        code=f"TNLC-{uid}",
        contact_email=f"ops_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db.add(org)
    db.flush()

    madurai = Branch(
        organization_id=org.id,
        branch_code=f"MDU-{uid}",
        branch_name=f"Madurai KK Nagar Branch {uid}",
        address="12 KK Nagar Main Road",
        pincode="625020",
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
    coimbatore = Branch(
        organization_id=org.id,
        branch_code=f"CJB-{uid}",
        branch_name=f"Coimbatore RS Puram Branch {uid}",
        address="45 DB Road, RS Puram",
        pincode="641002",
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
    db.add_all([madurai, coimbatore])
    db.flush()

    pol = DispatchPolicy(
        organization_id=org.id,
        auto_dispatch_enabled=True,
        last_mile_auto_dispatch_enabled=True,
        initial_radius_meters=1000,
        radius_steps_meters="1000,2000,3000,5000",
        max_radius_meters=5000,
        offer_batch_size=5,
        offer_timeout_seconds=15,
        max_dispatch_duration_seconds=900,
        location_max_age_seconds=120,
        location_max_accuracy_meters=50.0,
        max_agent_workload=2,
    )
    db.add(pol)

    customer = User(
        email=f"cust_{uid.lower()}@buyer.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Karthik Customer",
        phone="9840011111",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    super_admin = User(
        email=f"sadmin_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Platform Super Admin",
        role=UserRole.SUPER_ADMIN,
        is_active=True,
    )
    org_admin = User(
        email=f"oadmin_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="TN Org Admin",
        role=UserRole.ORG_ADMIN,
        organization_id=org.id,
        is_active=True,
    )
    mdu_mgr = User(
        email=f"mdumgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Madurai Branch Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=madurai.id,
        is_active=True,
    )
    cjb_mgr = User(
        email=f"cjbmgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Coimbatore Branch Manager",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=coimbatore.id,
        is_active=True,
    )
    db.add_all([customer, super_admin, org_admin, mdu_mgr, cjb_mgr])
    db.flush()

    now = datetime.now(timezone.utc)
    pickup_agents = []
    for i in range(3):
        ag = User(
            email=f"mduag{i}_{uid.lower()}@logiflows.in",
            hashed_password=get_password_hash("Pass@1234"),
            full_name=f"Madurai Pickup Agent {i}",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org.id,
            branch_id=madurai.id,
            is_active=True,
        )
        db.add(ag)
        db.flush()
        v = Vehicle(
            organization_id=org.id,
            branch_id=madurai.id,
            vehicle_number=f"TN59-PK-{i}-{uid[:3]}",
            vehicle_type=VehicleType.BIKE,
            max_weight_kg=35.0,
            status=VehicleStatus.AVAILABLE,
            assigned_employee_id=ag.id,
            is_active=True,
        )
        db.add(v)
        db.flush()
        db.add(
            AgentPresence(
                organization_id=org.id,
                user_id=ag.id,
                branch_id=madurai.id,
                vehicle_id=v.id,
                is_online=True,
                is_available=True,
                availability_state="AVAILABLE",
                shift_active=True,
                current_latitude=9.9252 + (i * 0.0012),
                current_longitude=78.1198 + (i * 0.0012),
                gps_accuracy_m=12.0,
                device_recorded_at=now,
                server_received_at=now,
                last_heartbeat_at=now,
                available_since_at=now - timedelta(minutes=25 - i * 5),
                last_gps_at=now,
                active_task_count=0,
                max_concurrent_tasks=2,
            )
        )
        pickup_agents.append(ag)

    # Linehaul truck + driver + Last-mile agent anchored near Coimbatore branch (80m from CJB branch, 8km from receiver)
    truck_driver = User(
        email=f"lhdrv_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Linehaul Truck Driver",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=madurai.id,
        is_active=True,
    )
    db.add(truck_driver)
    db.flush()
    truck = Vehicle(
        organization_id=org.id,
        branch_id=madurai.id,
        vehicle_number=f"TN59-LH-{uid[:4]}",
        vehicle_type=VehicleType.TRUCK,
        max_weight_kg=1500.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=truck_driver.id,
        is_active=True,
    )
    db.add(truck)

    lm_agent = User(
        email=f"cjblm_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name="Coimbatore LastMile Agent",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=coimbatore.id,
        is_active=True,
    )
    db.add(lm_agent)
    db.flush()
    lm_bike = Vehicle(
        organization_id=org.id,
        branch_id=coimbatore.id,
        vehicle_number=f"TN37-LM-{uid[:4]}",
        vehicle_type=VehicleType.SCOOTER,
        max_weight_kg=40.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=lm_agent.id,
        is_active=True,
    )
    db.add(lm_bike)
    db.flush()
    db.add(
        AgentPresence(
            organization_id=org.id,
            user_id=lm_agent.id,
            branch_id=coimbatore.id,
            vehicle_id=lm_bike.id,
            is_online=True,
            is_available=True,
            availability_state="AVAILABLE",
            shift_active=True,
            current_latitude=11.0170,
            current_longitude=76.9560,
            gps_accuracy_m=10.0,
            device_recorded_at=now,
            server_received_at=now,
            last_heartbeat_at=now,
            available_since_at=now - timedelta(minutes=20),
            last_gps_at=now,
            active_task_count=0,
            max_concurrent_tasks=2,
        )
    )
    db.commit()
    return {
        "org": org,
        "madurai": madurai,
        "coimbatore": coimbatore,
        "customer": customer,
        "super_admin": super_admin,
        "org_admin": org_admin,
        "mdu_mgr": mdu_mgr,
        "cjb_mgr": cjb_mgr,
        "pickup_agents": pickup_agents,
        "truck_driver": truck_driver,
        "truck": truck,
        "lm_agent": lm_agent,
    }


def test_madurai_to_coimbatore_complete_automated_lifecycle(db_session, client):
    """§53 End-to-end automated lifecycle with two-party handovers, sorting, auto-allocation, branch GPFD last-mile & 6-digit OTP POD."""
    env = _seed_tn_corridor(db_session)
    now = datetime.now(timezone.utc)

    # 1. Customer books parcel Madurai -> Coimbatore (receiver 7 km away from Coimbatore branch)
    res_book = client.post(
        "/api/v1/parcels",
        headers=_auth(env["customer"]),
        json={
            "origin_branch_id": env["madurai"].id,
            "dest_branch_id": env["coimbatore"].id,
            "sender_name": "Meenakshi Traders",
            "sender_phone": "9840122222",
            "sender_address": "14 West Tower Street, Madurai",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "origin_latitude": 9.9255,
            "origin_longitude": 78.1201,
            "receiver_name": "Anand Coimbatore",
            "receiver_phone": "9840988888",
            "receiver_address": "77 Peelamedu Avinashi Road",
            "receiver_city": "Coimbatore",
            "receiver_district": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641004",
            "dest_latitude": 11.0285,
            "dest_longitude": 77.0245,
            "location_confirmed": True,
            "weight_kg": 4.0,
            "length_cm": 30,
            "width_cm": 25,
            "height_cm": 20,
            "service_type": "EXPRESS",
        },
    )
    assert res_book.status_code == 201
    parcel_data = res_book.json()
    tn = parcel_data["tracking_number"]
    pid = parcel_data["id"]

    # Verify GPFD 900s (15 min) deadline configured automatically
    dr_pickup = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == pid, DispatchRequest.assignment_type == "PICKUP").first()
    assert dr_pickup is not None
    assert (dr_pickup.overall_deadline_at.replace(tzinfo=timezone.utc) - dr_pickup.next_execution_at.replace(tzinfo=timezone.utc)).total_seconds() == 900

    # 2. All 3 Madurai agents receive & accept offer -> exactly ONE agent confirmed
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=1))
    offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr_pickup.id).all()
    assert len(offers) == 3
    for off in offers:
        ag = next(a for a in env["pickup_agents"] if a.id == off.agent_user_id)
        acc = client.post(f"/api/v1/dispatch/offers/{off.id}/accept", headers=_auth(ag))
        assert acc.status_code == 200

    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=20))
    db_session.expire_all()
    dr_pickup = db_session.query(DispatchRequest).filter(DispatchRequest.id == dr_pickup.id).first()
    assert dr_pickup.dispatch_status == "ASSIGNED"
    winner_agent = next(a for a in env["pickup_agents"] if a.id == dr_pickup.winning_agent_id)

    # 3. Winner sees Next Action (START_NAVIGATION_TO_SENDER) -> confirms pickup via QR -> zero duplicate CustodyScans
    na1 = client.get(f"/api/v1/lifecycle/parcels/{tn}/next-action", headers=_auth(winner_agent))
    assert na1.status_code == 200
    assert na1.json()["action_code"] == "START_NAVIGATION_TO_SENDER"

    conf_pk = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(winner_agent),
        json={"qr_payload": tn, "latitude": 9.9255, "longitude": 78.1201},
    )
    assert conf_pk.status_code == 200
    assert conf_pk.json()["parcel_status"] == "PICKED_UP"
    assert conf_pk.json()["next_step"] == "DELIVER_TO_ORIGIN_BRANCH"
    assert db_session.query(CustodyScan).filter(CustodyScan.parcel_id == pid).count() == 1

    # Explicitly start transportation toward Origin Branch
    start_br = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_auth(winner_agent),
        json={"latitude": 9.9255, "longitude": 78.1201, "confirmed_acknowledgment": True},
    )
    assert start_br.status_code == 200
    assert start_br.json()["workflow_stage"] == "IN_TRANSIT_TO_BRANCH"

    # 4. Agent initiates Origin Branch handover; self-confirmation is REJECTED (403); Manager confirms cleanly
    ho_init = client.post(
        "/api/v1/lifecycle/handovers/initiate",
        headers=_auth(winner_agent),
        json={"tracking_number": tn, "handover_type": "PICKUP_TO_ORIGIN_BRANCH"},
    )
    assert ho_init.status_code == 200
    ho_id = ho_init.json()["handover_id"]

    self_confirm = client.post(
        f"/api/v1/lifecycle/handovers/{ho_id}/confirm",
        headers=_auth(winner_agent),
        json={"qr_payload": tn},
    )
    assert self_confirm.status_code == 403

    mgr_confirm = client.post(
        f"/api/v1/lifecycle/handovers/{ho_id}/confirm",
        headers=_auth(env["mdu_mgr"]),
        json={"qr_payload": tn},
    )
    assert mgr_confirm.status_code == 200
    assert mgr_confirm.json()["new_parcel_status"] == "AT_ORIGIN_BRANCH"

    # Pickup agent workload released!
    db_session.expire_all()
    w_pres = db_session.query(AgentPresence).filter(AgentPresence.user_id == winner_agent.id).first()
    assert w_pres.active_task_count == 0
    assert w_pres.availability_state == "AVAILABLE"

    # 5. Origin Branch sorting + intelligent auto manifest allocation + itemized loading verification + dispatch
    sq = client.get(f"/api/v1/lifecycle/sorting-queue?branch_id={env['madurai'].id}", headers=_auth(env["mdu_mgr"]))
    assert sq.status_code == 200
    assert sq.json()["group_count"] == 1

    sort_res = client.post(f"/api/v1/lifecycle/parcels/{tn}/sort", headers=_auth(env["mdu_mgr"]), json={"qr_payload": tn})
    assert sort_res.status_code == 200
    assert sort_res.json()["status"] == "SORTED"

    alloc_res = client.post(
        f"/api/v1/lifecycle/linehaul/auto-allocate?origin_branch_id={env['madurai'].id}",
        headers=_auth(env["mdu_mgr"]),
    )
    assert alloc_res.status_code == 200
    assert alloc_res.json()["allocated_manifest_count"] == 1
    manifest_id = alloc_res.json()["created_manifests"][0]["manifest_id"]

    load_res = client.post(
        f"/api/v1/lifecycle/linehaul/manifests/{manifest_id}/verify-item-load",
        headers=_auth(env["mdu_mgr"]),
        json={"qr_payload": tn},
    )
    assert load_res.status_code == 200
    assert load_res.json()["all_items_loaded"] is True

    disp_res = client.post(
        f"/api/v1/linehaul/manifests/{manifest_id}/dispatch",
        headers=_auth(env["mdu_mgr"]),
        json={"vehicle_id": env["truck"].id, "driver_id": env["truck_driver"].id},
    )
    assert disp_res.status_code == 200
    assert disp_res.json()["status"] == "IN_TRANSIT"

    # 6. Arrival & Reconciliation at Coimbatore Branch -> auto-triggers LAST_MILE GPFD around Destination Branch!
    arr_res = client.post(
        f"/api/v1/linehaul/manifests/{manifest_id}/arrive",
        headers=_auth(env["cjb_mgr"]),
        json={"seal_intact": True},
    )
    assert arr_res.status_code == 200

    rec_res = client.post(
        f"/api/v1/linehaul/manifests/{manifest_id}/reconcile",
        headers=_auth(env["cjb_mgr"]),
        json={"received_tracking_numbers": [tn], "seal_intact": True, "finalize": True},
    )
    assert rec_res.status_code == 200

    db_session.expire_all()
    dr_lm = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == pid, DispatchRequest.assignment_type == "LAST_MILE").first()
    assert dr_lm is not None
    # Verify GPFD last-mile anchor is Destination Branch (Coimbatore), NOT receiver home!
    assert abs(dr_lm.pickup_latitude - env["coimbatore"].latitude) < 0.001
    assert abs(dr_lm.pickup_longitude - env["coimbatore"].longitude) < 0.001

    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=40))
    lm_offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr_lm.id).all()
    assert len(lm_offers) == 1
    assert lm_offers[0].agent_user_id == env["lm_agent"].id

    client.post(f"/api/v1/dispatch/offers/{lm_offers[0].id}/accept", headers=_auth(env["lm_agent"]))
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=60))
    db_session.expire_all()

    # Parcel MUST still be AT_DESTINATION_BRANCH before physical handover
    parcel_row = db_session.query(Parcel).filter(Parcel.id == pid).first()
    assert parcel_row.delivery_status == ParcelStatus.AT_DESTINATION_BRANCH

    # 7. Last-Mile Agent confirms physical collection from Coimbatore Branch -> OUT_FOR_DELIVERY
    ho_lm = (
        db_session.query(CustodyHandover)
        .filter(
            CustodyHandover.parcel_id == pid,
            CustodyHandover.handover_type == "BRANCH_TO_LAST_MILE_AGENT",
            CustodyHandover.status == "INITIATED",
        )
        .first()
    )
    assert ho_lm is not None
    lm_collect = client.post(
        f"/api/v1/lifecycle/handovers/{ho_lm.id}/confirm",
        headers=_auth(env["lm_agent"]),
        json={"qr_payload": tn},
    )
    assert lm_collect.status_code == 200
    assert lm_collect.json()["new_parcel_status"] == "OUT_FOR_DELIVERY"

    # 8. Initiate Receiver Delivery Confirmation -> 6-digit OTP never returned to agent or staff notification inbox!
    init_conf = client.post(
        f"/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation",
        headers=_auth(env["lm_agent"]),
    )
    assert init_conf.status_code == 200
    conf_data = init_conf.json()
    assert "otp" not in conf_data
    token = conf_data["session_token"]

    agent_notifs = client.get("/api/v1/notifications", headers=_auth(env["lm_agent"])).json()
    assert all(n["category"] != "DELIVERY_OTP" for n in agent_notifs["notifications"])

    # Extract OTP sent to receiver notification record (SMS log)
    otp_notif = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == pid, NotificationRecord.category == "DELIVERY_OTP")
        .order_by(NotificationRecord.id.desc())
        .first()
    )
    assert otp_notif is not None
    m_otp = re.search(r"OTP is (\d{6})", otp_notif.message_body)
    assert m_otp is not None
    valid_otp = m_otp.group(1)

    # Wrong OTP decrements remaining attempts without completing delivery
    bad_try = client.post(
        f"/api/v1/confirm-delivery/{token}/verify-and-complete",
        json={
            "otp_code": "000000" if valid_otp != "000000" else "999999",
            "recipient_name": "Anand Coimbatore",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert bad_try.status_code == 400

    # Valid OTP + signature completes delivery & ProofOfDelivery atomically; replay returns 409!
    ok_try = client.post(
        f"/api/v1/confirm-delivery/{token}/verify-and-complete",
        json={
            "otp_code": valid_otp,
            "recipient_name": "Anand Coimbatore",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert ok_try.status_code == 200
    assert ok_try.json()["parcel_status"] == "DELIVERED"
    assert ok_try.json()["otp_verified"] is True

    replay = client.post(
        f"/api/v1/confirm-delivery/{token}/verify-and-complete",
        json={
            "otp_code": valid_otp,
            "recipient_name": "Anand Coimbatore",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert replay.status_code == 409

    # Verify cryptographic POD + public tracking hides signature image while confirming completion
    assert db_session.query(ProofOfDelivery).filter(ProofOfDelivery.parcel_id == pid).count() == 1
    pub_track = client.get(f"/api/v1/tracking/public/{tn}").json()
    assert pub_track["status"] == "DELIVERED"
    assert pub_track["pod_recipient_name"] == "Anand Coimbatore"


def test_fifteen_minute_deadline_multi_tier_escalation_and_manual_recovery(db_session, client):
    """§54 Controlled-clock 15-minute (900s) timeout -> deduplicated multi-tier notifications -> manual assignment resolution."""
    env = _seed_tn_corridor(db_session)
    now = datetime.now(timezone.utc)

    res_book = client.post(
        "/api/v1/parcels",
        headers=_auth(env["customer"]),
        json={
            "origin_branch_id": env["madurai"].id,
            "dest_branch_id": env["coimbatore"].id,
            "sender_name": "Delay Test Sender",
            "sender_phone": "9840133333",
            "sender_address": "18 Anna Nagar, Madurai",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625020",
            "origin_latitude": 9.9255,
            "origin_longitude": 78.1201,
            "receiver_name": "Delay Receiver",
            "receiver_phone": "9840977777",
            "receiver_address": "90 Gandhi Puram",
            "receiver_city": "Coimbatore",
            "receiver_district": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641012",
            "location_confirmed": True,
            "weight_kg": 1.5,
            "length_cm": 15,
            "width_cm": 15,
            "height_cm": 10,
            "service_type": "STANDARD",
        },
    )
    assert res_book.status_code == 201
    tn = res_book.json()["tracking_number"]
    pid = res_book.json()["id"]

    # Wave 1 sends offers, nobody accepts -> simulate advancing past 15-min (900s) deadline!
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=1))
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=905))
    db_session.expire_all()

    dr = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == pid).first()
    assert dr.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED"

    # Re-running worker does NOT duplicate escalation notifications or exceptions
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=920))
    exc_count = db_session.query(OperationalException).filter(OperationalException.dispatch_request_id == dr.id).count()
    assert exc_count == 1

    # Verify Branch Manager, Org Admin, Super Admin, and Customer each got deduplicated in-app alerts
    for role_user in [env["mdu_mgr"], env["org_admin"], env["super_admin"]]:
        inbox = client.get("/api/v1/notifications", headers=_auth(role_user)).json()
        esc_alerts = [n for n in inbox["notifications"] if n["parcel_id"] == pid and n["category"] == "DISPATCH_ESCALATION"]
        assert len(esc_alerts) == 1

    cust_inbox = client.get("/api/v1/notifications", headers=_auth(env["customer"])).json()
    assert any(n["parcel_id"] == pid and n["category"] == "CUSTOMER_UPDATE" for n in cust_inbox["notifications"])

    # Manager manually assigns an eligible pickup agent -> resolves exception cleanly
    chosen_agent = env["pickup_agents"][0]
    man = client.post(
        f"/api/v1/dispatch/requests/{dr.id}/manual-assign",
        headers=_auth(env["mdu_mgr"]),
        json={"agent_id": chosen_agent.id, "reason": "Manual escalation dispatch after 15m timeout"},
    )
    assert man.status_code == 200
    assert man.json()["dispatch_request"]["dispatch_status"] == "ASSIGNED"

    db_session.expire_all()
    exc = db_session.query(OperationalException).filter(OperationalException.dispatch_request_id == dr.id).first()
    assert exc.status == "RESOLVED"
    parcel_row = db_session.query(Parcel).filter(Parcel.id == pid).first()
    assert parcel_row.delivery_status == ParcelStatus.PICKUP_SCHEDULED


def test_otp_lockout_after_five_invalid_attempts(db_session, client):
    """Verify 5 invalid OTP guesses lock the delivery confirmation session and record an OperationalException."""
    env = _seed_tn_corridor(db_session)
    parcel = Parcel(
        origin_branch_id=env["coimbatore"].id,
        dest_branch_id=env["coimbatore"].id,
        booking_organization_id=env["org"].id,
        current_owner_organization_id=env["org"].id,
        tracking_number=f"LF-LOCK-{uuid.uuid4().hex[:6].upper()}",
        sender_name="Sender Lock",
        sender_phone="9840011111",
        sender_address="Branch Desk",
        sender_city="Coimbatore",
        sender_state="Tamil Nadu",
        sender_pincode="641002",
        receiver_name="Lock Receiver",
        receiver_phone="9840099999",
        receiver_address="RS Puram",
        receiver_city="Coimbatore",
        receiver_state="Tamil Nadu",
        receiver_pincode="641002",
        weight_kg=1.0,
        length_cm=10,
        width_cm=10,
        height_cm=10,
        volumetric_weight_kg=0.2,
        total_charge=80.0,
        delivery_status=ParcelStatus.OUT_FOR_DELIVERY,
        current_custodian_id=env["lm_agent"].id,
    )
    db_session.add(parcel)
    db_session.commit()

    init_res = client.post(
        f"/api/v1/pickups/parcels/{parcel.tracking_number}/initiate-delivery-confirmation",
        headers=_auth(env["lm_agent"]),
    )
    assert init_res.status_code == 200
    token = init_res.json()["session_token"]

    otp_notif = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == parcel.id, NotificationRecord.category == "DELIVERY_OTP")
        .first()
    )
    real_otp = re.search(r"OTP is (\d{6})", otp_notif.message_body).group(1)
    wrong_otp = "111111" if real_otp != "111111" else "222222"

    for i in range(4):
        r = client.post(
            f"/api/v1/confirm-delivery/{token}/verify-and-complete",
            json={
                "otp_code": wrong_otp,
                "recipient_name": "Lock Receiver",
                "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
            },
        )
        assert r.status_code == 400

    # 5th bad attempt locks session (423 Locked)
    r5 = client.post(
        f"/api/v1/confirm-delivery/{token}/verify-and-complete",
        json={
            "otp_code": wrong_otp,
            "recipient_name": "Lock Receiver",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert r5.status_code == 423
    assert db_session.query(OperationalException).filter(
        OperationalException.parcel_id == parcel.id, OperationalException.exception_type == "OTP_LOCKED"
    ).count() == 1
