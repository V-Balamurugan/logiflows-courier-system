"""End-to-end tests for Manual-First Courier Workflow and unified Logi@123 baseline auth."""
from __future__ import annotations

import re
import uuid

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.models.auto_dispatch import DispatchPolicy, DispatchRequest
from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence
from app.models.enums import (
    AssignmentStatus,
    OperatingStatus,
    ParcelStatus,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.notification import NotificationRecord
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _seed_manual_env(db):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"Madurai Swift Express {uid}",
        code=f"MSE-{uid}",
        contact_email=f"ops_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    rival_org = Organization(
        name=f"Rival Logistics {uid}",
        code=f"RIV-{uid}",
        contact_email=f"riv_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db.add_all([org, rival_org])
    db.flush()

    br_origin = Branch(
        organization_id=org.id,
        branch_code=f"MDU-{uid}",
        branch_name=f"Madurai West Hub {uid}",
        address="12 West Tower St",
        pincode="625001",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"mdu_{uid.lower()}@logiflows.in",
        contact_phone="9840100101",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_hub=True,
        is_active=True,
    )
    br_dest = Branch(
        organization_id=org.id,
        branch_code=f"CHE-{uid}",
        branch_name=f"Chennai Guindy Hub {uid}",
        address="88 Anna Salai, Guindy",
        pincode="600032",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"che_{uid.lower()}@logiflows.in",
        contact_phone="9840200202",
        latitude=13.0067,
        longitude=80.2206,
        operating_status=OperatingStatus.ACTIVE,
        is_hub=True,
        is_active=True,
    )
    rival_branch = Branch(
        organization_id=rival_org.id,
        branch_code=f"RBR-{uid}",
        branch_name=f"Rival Branch {uid}",
        address="99 Other Rd",
        pincode="600001",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"rbr_{uid.lower()}@logiflows.in",
        contact_phone="9840300303",
        latitude=13.0827,
        longitude=80.2707,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db.add_all([br_origin, br_dest, rival_branch])
    db.flush()

    db.add(
        DispatchPolicy(
            organization_id=org.id,
            auto_dispatch_enabled=False,
            allow_direct_delivery=False,
        )
    )

    customer = User(
        email=f"cust_man_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Arun Customer",
        phone="9840111222",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    mgr_origin = User(
        email=f"mgr_mdu_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Suresh Origin Manager",
        employee_code=f"EMP-MGR-O-{uid}",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br_origin.id,
        is_active=True,
    )
    mgr_dest = User(
        email=f"mgr_che_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Kavitha Dest Manager",
        employee_code=f"EMP-MGR-D-{uid}",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br_dest.id,
        is_active=True,
    )
    agent1 = User(
        email=f"ag1_man_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Karthik Pickup One",
        employee_code=f"EMP-AG1-{uid}",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_origin.id,
        licensed_vehicle_types="BIKE,VAN",
        is_active=True,
    )
    agent2 = User(
        email=f"ag2_man_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Vijay Pickup Two",
        employee_code=f"EMP-AG2-{uid}",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_origin.id,
        licensed_vehicle_types="BIKE,VAN",
        is_active=True,
    )
    linehaul_driver = User(
        email=f"drv_man_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Murugan Linehaul Driver",
        employee_code=f"EMP-DRV-{uid}",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_origin.id,
        licensed_vehicle_types="TRUCK,VAN",
        is_active=True,
    )
    dest_agent = User(
        email=f"dest_ag_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Prakash Chennai Agent",
        employee_code=f"EMP-DAG-{uid}",
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_dest.id,
        licensed_vehicle_types="BIKE,VAN",
        is_active=True,
    )
    rival_mgr = User(
        email=f"riv_mgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Rival Manager",
        employee_code=f"EMP-RIV-{uid}",
        role=UserRole.BRANCH_MANAGER,
        organization_id=rival_org.id,
        branch_id=rival_branch.id,
        is_active=True,
    )
    db.add_all([customer, mgr_origin, mgr_dest, agent1, agent2, linehaul_driver, dest_agent, rival_mgr])
    db.flush()

    pickup_veh = Vehicle(
        organization_id=org.id,
        branch_id=br_origin.id,
        vehicle_number=f"TN59-PK-{uid[:4]}",
        vehicle_type=VehicleType.BIKE,
        max_weight_kg=50.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=agent2.id,
        is_active=True,
    )
    linehaul_truck = Vehicle(
        organization_id=org.id,
        branch_id=br_origin.id,
        vehicle_number=f"TN59-LH-{uid[:4]}",
        vehicle_type=VehicleType.TRUCK,
        max_weight_kg=2000.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=linehaul_driver.id,
        is_active=True,
    )
    dest_veh = Vehicle(
        organization_id=org.id,
        branch_id=br_dest.id,
        vehicle_number=f"TN09-LM-{uid[:4]}",
        vehicle_type=VehicleType.VAN,
        max_weight_kg=400.0,
        status=VehicleStatus.AVAILABLE,
        assigned_employee_id=dest_agent.id,
        is_active=True,
    )
    db.add_all([pickup_veh, linehaul_truck, dest_veh])
    db.flush()

    for idx, ag in enumerate([agent1, agent2, dest_agent]):
        is_dest = ag.id == dest_agent.id
        db.add(
            AgentPresence(
                organization_id=org.id,
                user_id=ag.id,
                branch_id=br_dest.id if is_dest else br_origin.id,
                vehicle_id=dest_veh.id if is_dest else (pickup_veh.id if ag.id == agent2.id else None),
                is_online=True,
                is_available=True,
                availability_state="AVAILABLE",
                current_latitude=13.0050 if is_dest else 9.9200 + idx * 0.002,
                current_longitude=80.2210 if is_dest else 78.1160 + idx * 0.002,
                gps_accuracy_m=10.0,
                active_task_count=0,
                max_concurrent_tasks=6,
            )
        )
    db.commit()
    return {
        "uid": uid,
        "org": org,
        "rival_org": rival_org,
        "br_origin": br_origin,
        "br_dest": br_dest,
        "customer": customer,
        "mgr_origin": mgr_origin,
        "mgr_dest": mgr_dest,
        "agent1": agent1,
        "agent2": agent2,
        "linehaul_driver": linehaul_driver,
        "dest_agent": dest_agent,
        "rival_mgr": rival_mgr,
        "pickup_veh": pickup_veh,
        "linehaul_truck": linehaul_truck,
        "dest_veh": dest_veh,
    }


def test_seeded_accounts_authenticate_with_logi123_and_manual_mode_default(client):
    """Baseline seeded accounts authenticate with Logi@123 and manual workflow mode is default."""
    assert settings.LOGISTICS_WORKFLOW_MODE.lower() == "manual"
    assert settings.is_manual_mode is True

    wf = client.get("/api/v1/lifecycle/workflow-mode")
    assert wf.status_code == 200
    body = wf.json()
    assert body["logistics_workflow_mode"] == "manual"
    assert body["is_manual_mode"] is True
    assert body["auto_pickup_assignment_enabled"] is False
    assert body["auto_last_mile_assignment_enabled"] is False
    assert body["auto_vehicle_allocation_enabled"] is False

    for email in [
        "superadmin@logiflows.com",
        "orgadmin@logiflows.com",
        "manager.mumbai@logiflows.com",
        "agent.rahul@logiflows.com",
        "customer@example.com",
    ]:
        res = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "Logi@123"},
        )
        assert res.status_code == 200, f"Login with Logi@123 failed for {email}: {res.text}"
        assert res.json().get("access_token")


def test_complete_manual_end_to_end_courier_lifecycle(db_session, client):
    """Execute complete manual workflow: Booking -> Review -> Decline & Manual Reassign -> QR Pickup -> Origin Handover -> Sort -> Manual Linehaul Manifest -> Itemized Loading QR -> Driver Accept & Dispatch -> Reconcile -> Manual Last-Mile -> OTP+Signature POD."""
    env = _seed_manual_env(db_session)

    # 1. Customer Books Parcel -> NO automatic GPFD dispatch request in manual mode
    book_res = client.post(
        "/api/v1/parcels",
        headers=_auth(env["customer"]),
        json={
            "origin_branch_id": env["br_origin"].id,
            "dest_branch_id": env["br_dest"].id,
            "sender_name": "Arun Customer",
            "sender_phone": "9840111222",
            "sender_address": "44 West Masi St",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Lakshmi Receiver",
            "receiver_phone": "9840998877",
            "receiver_address": "18 Guindy Industrial Estate",
            "receiver_city": "Chennai",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "600032",
            "weight_kg": 4.2,
            "length_cm": 24.0,
            "width_cm": 18.0,
            "height_cm": 12.0,
            "parcel_type": "ELECTRONICS",
            "service_type": "EXPRESS",
            "payment_method": "UPI",
            "origin_latitude": 9.9260,
            "origin_longitude": 78.1210,
            "dest_latitude": 13.0070,
            "dest_longitude": 80.2215,
        },
    )
    assert book_res.status_code == 201, book_res.text
    parcel_data = book_res.json()
    tn = parcel_data["tracking_number"]
    pid = parcel_data["id"]

    assert parcel_data["delivery_status"] == "BOOKED"
    assert parcel_data["review_status"] == "PENDING_REVIEW"
    assert parcel_data["shipment_plan_confirmed"] is False
    assert parcel_data["company_name"] == env["org"].name
    assert parcel_data["origin_branch_name"] == env["br_origin"].branch_name
    assert parcel_data["dest_branch_name"] == env["br_dest"].branch_name

    # Confirm zero automatic GPFD dispatch / assignment was spawned in manual mode
    assert db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == pid).count() == 0
    assert db_session.query(DeliveryAssignment).filter(DeliveryAssignment.parcel_id == pid).count() == 0

    # 2. Branch recommendations & Manual Booking Review / Plan Confirmation
    rec_res = client.get(f"/api/v1/parcels/{tn}/branch-recommendations", headers=_auth(env["mgr_origin"]))
    assert rec_res.status_code == 200
    assert len(rec_res.json()["recommended_origin_branches"]) >= 1
    assert len(rec_res.json()["recommended_dest_branches"]) >= 1

    # Rival manager cannot review across company boundary
    cross_rev = client.post(
        f"/api/v1/parcels/{tn}/review",
        headers=_auth(env["rival_mgr"]),
        json={"action": "APPROVE", "confirm_shipment_plan": True},
    )
    assert cross_rev.status_code in (403, 404)

    rev_res = client.post(
        f"/api/v1/parcels/{tn}/review",
        headers=_auth(env["mgr_origin"]),
        json={
            "action": "APPROVE",
            "origin_branch_id": env["br_origin"].id,
            "dest_branch_id": env["br_dest"].id,
            "confirm_shipment_plan": True,
            "notes": "Verified address and branch route",
        },
    )
    assert rev_res.status_code == 200, rev_res.text
    rev_data = rev_res.json()
    assert rev_data["review_status"] == "APPROVED"
    assert rev_data["shipment_plan_confirmed"] is True
    assert rev_data["reviewed_by_name"] == env["mgr_origin"].full_name

    # 3. Operations Center shows parcel awaiting pickup assignment
    ops1 = client.get("/api/v1/lifecycle/operations-center", headers=_auth(env["mgr_origin"])).json()
    assert ops1["counts"]["awaiting_pickup_assignment"] >= 1

    # 4. Eligible Agents Filter returns rich identity fields
    elig = client.get(
        f"/api/v1/assignments/eligible-agents?parcel_id={pid}&search={env['agent1'].employee_code}",
        headers=_auth(env["mgr_origin"]),
    )
    assert elig.status_code == 200
    agents_list = elig.json()["agents"]
    assert len(agents_list) == 1
    assert agents_list[0]["employee_code"] == env["agent1"].employee_code
    assert agents_list[0]["company_name"] == env["org"].name
    assert agents_list[0]["branch_name"] == env["br_origin"].branch_name

    # 5. Manager assigns agent1 manually; agent1 declines -> NO auto-reassignment
    asn1 = client.post(
        "/api/v1/assignments",
        headers=_auth(env["mgr_origin"]),
        json={
            "parcel_id": pid,
            "employee_id": env["agent1"].id,
            "assignment_type": "PICKUP",
        },
    )
    assert asn1.status_code == 201, asn1.text
    asn1_id = asn1.json()["id"]
    assert asn1.json()["assigned_by_name"] == env["mgr_origin"].full_name

    dec = client.post(
        f"/api/v1/lifecycle/assignments/{asn1_id}/decline",
        headers=_auth(env["agent1"]),
        json={"reason": "Vehicle breakdown at West Tower"},
    )
    assert dec.status_code == 200, dec.text
    db_session.expire_all()
    assert db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == pid).count() == 0
    assert (
        db_session.query(DeliveryAssignment)
        .filter(DeliveryAssignment.parcel_id == pid, DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]))
        .count()
        == 0
    )

    # Operations Center reflects declined pickup bucket
    ops_dec = client.get("/api/v1/lifecycle/operations-center", headers=_auth(env["mgr_origin"])).json()
    assert any(x["tracking_number"] == tn for x in ops_dec["queues"]["pickup_declined"])

    # 6. Manager manually reassigns to agent2 -> agent2 accepts -> pickup lifecycle
    asn2 = client.post(
        "/api/v1/assignments",
        headers=_auth(env["mgr_origin"]),
        json={
            "parcel_id": pid,
            "employee_id": env["agent2"].id,
            "vehicle_id": env["pickup_veh"].id,
            "assignment_type": "PICKUP",
        },
    )
    assert asn2.status_code == 201, asn2.text
    asn2_data = asn2.json()
    assert asn2_data["employee_code"] == env["agent2"].employee_code
    assert asn2_data["vehicle_number"] == env["pickup_veh"].vehicle_number

    acc2 = client.post(f"/api/v1/lifecycle/assignments/{asn2_data['id']}/accept", headers=_auth(env["agent2"]))
    assert acc2.status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-pickup-navigation",
        headers=_auth(env["agent2"]),
        json={"latitude": 9.9220, "longitude": 78.1170},
    ).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup-arrival",
        headers=_auth(env["agent2"]),
        json={"latitude": 9.9260, "longitude": 78.1210, "accuracy_m": 8},
    ).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
        headers=_auth(env["agent2"]),
        json={"qr_payload": tn, "latitude": 9.9260, "longitude": 78.1210},
    ).status_code == 200

    pk = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(env["agent2"]),
        json={"qr_payload": tn, "latitude": 9.9260, "longitude": 78.1210, "confirmed_acknowledgment": True},
    )
    assert pk.status_code == 200, pk.text
    assert pk.json()["next_destination"]["next_destination_type"] == "ORIGIN_BRANCH"

    tr_br = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_auth(env["agent2"]),
        json={"latitude": 9.9260, "longitude": 78.1210, "confirmed_acknowledgment": True},
    )
    assert tr_br.status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-branch-arrival",
        headers=_auth(env["agent2"]),
        json={"latitude": 9.9252, "longitude": 78.1198},
    ).status_code == 200

    # Public tracking uses non-PII agent label + real company/branch names
    pub_mid = client.get(f"/api/v1/tracking/public/{tn}").json()
    assert pub_mid["company_name"] == env["org"].name
    assert pub_mid["assigned_agent_employee_code"] == env["agent2"].employee_code

    # 7. Two-Party Handover -> Origin Branch Receive & Sorting
    ho_init = client.post(
        "/api/v1/lifecycle/handovers/initiate",
        headers=_auth(env["agent2"]),
        json={"tracking_number": tn, "handover_type": "PICKUP_TO_ORIGIN_BRANCH", "qr_payload": tn},
    )
    assert ho_init.status_code == 200, ho_init.text
    ho_id = ho_init.json()["handover_id"]

    # Same actor cannot self-confirm two-party handover
    self_conf = client.post(
        f"/api/v1/lifecycle/handovers/{ho_id}/confirm",
        headers=_auth(env["agent2"]),
        json={"qr_payload": tn},
    )
    assert self_conf.status_code in (400, 403, 409)

    ho_conf = client.post(
        f"/api/v1/lifecycle/handovers/{ho_id}/confirm",
        headers=_auth(env["mgr_origin"]),
        json={"qr_payload": tn},
    )
    assert ho_conf.status_code == 200, ho_conf.text
    assert ho_conf.json()["new_parcel_status"] == "AT_ORIGIN_BRANCH"

    sort_res = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/sort",
        headers=_auth(env["mgr_origin"]),
        json={"qr_payload": tn},
    )
    assert sort_res.status_code == 200
    assert sort_res.json()["status"] == "SORTED"

    # 8. Manual Vehicle & Driver Allocation + Manifest Creation
    man_res = client.post(
        "/api/v1/linehaul/manifests",
        headers=_auth(env["mgr_origin"]),
        json={
            "origin_branch_id": env["br_origin"].id,
            "dest_branch_id": env["br_dest"].id,
            "vehicle_id": env["linehaul_truck"].id,
            "driver_id": env["linehaul_driver"].id,
            "seal_number": f"SEAL-M-{env['uid']}",
            "parcel_ids": [pid],
            "notes": "Night Chennai express trunk",
        },
    )
    assert man_res.status_code == 201, man_res.text
    manifest = man_res.json()
    m_id = manifest["id"]
    assert manifest["company_name"] == env["org"].name
    assert manifest["driver_employee_code"] == env["linehaul_driver"].employee_code
    assert manifest["allocated_by_name"] == env["mgr_origin"].full_name
    assert manifest["vehicle_number"] == env["linehaul_truck"].vehicle_number

    # Itemized QR loading verification (duplicate scan rejected cleanly or idempotent check)
    load_res = client.post(
        f"/api/v1/lifecycle/linehaul/manifests/{m_id}/verify-item-load",
        headers=_auth(env["mgr_origin"]),
        json={"qr_payload": tn},
    )
    assert load_res.status_code == 200, load_res.text
    assert load_res.json()["all_items_loaded"] is True

    # Assigned driver accepts manifest and departs
    acc_man = client.post(f"/api/v1/linehaul/manifests/{m_id}/accept", headers=_auth(env["linehaul_driver"]))
    assert acc_man.status_code == 200, acc_man.text
    assert acc_man.json()["driver_accepted_at"] is not None

    disp_res = client.post(
        f"/api/v1/linehaul/manifests/{m_id}/dispatch",
        headers=_auth(env["linehaul_driver"]),
        json={"vehicle_id": env["linehaul_truck"].id, "driver_id": env["linehaul_driver"].id},
    )
    assert disp_res.status_code == 200, disp_res.text
    assert disp_res.json()["status"] == "IN_TRANSIT"

    # 9. Destination Arrival & Reconciliation -> AT_DESTINATION_BRANCH
    arr_res = client.post(
        f"/api/v1/linehaul/manifests/{m_id}/arrive",
        headers=_auth(env["linehaul_driver"]),
        json={"seal_intact": True},
    )
    assert arr_res.status_code == 200
    assert arr_res.json()["status"] == "ARRIVED"

    rec_man = client.post(
        f"/api/v1/linehaul/manifests/{m_id}/reconcile",
        headers=_auth(env["mgr_dest"]),
        json={
            "received_tracking_numbers": [tn],
            "damaged_tracking_numbers": [],
            "missing_tracking_numbers": [],
            "excess_tracking_numbers": [],
            "seal_intact": True,
            "finalize": True,
        },
    )
    assert rec_man.status_code == 200, rec_man.text
    assert rec_man.json()["received_count"] == 1

    # 10. Manual Last-Mile Assignment -> Out for Delivery -> OTP + Signature POD -> DELIVERED
    lm_asn = client.post(
        "/api/v1/assignments",
        headers=_auth(env["mgr_dest"]),
        json={
            "parcel_id": pid,
            "employee_id": env["dest_agent"].id,
            "vehicle_id": env["dest_veh"].id,
            "assignment_type": "LAST_MILE",
        },
    )
    assert lm_asn.status_code == 201, lm_asn.text
    lm_id = lm_asn.json()["id"]

    assert client.post(f"/api/v1/lifecycle/assignments/{lm_id}/accept", headers=_auth(env["dest_agent"])).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_auth(env["dest_agent"]),
        json={"latitude": 13.0067, "longitude": 80.2206, "confirmed_acknowledgment": True},
    ).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-receiver-arrival",
        headers=_auth(env["dest_agent"]),
        json={"latitude": 13.0070, "longitude": 80.2215},
    ).status_code == 200

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/verify-delivery-qr",
        headers=_auth(env["dest_agent"]),
        json={"qr_payload": tn},
    ).status_code == 200

    pod_init = client.post(
        f"/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation",
        headers=_auth(env["dest_agent"]),
    )
    assert pod_init.status_code == 200, pod_init.text
    session_token = pod_init.json()["session_token"]

    otp_rec = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == pid, NotificationRecord.category == "DELIVERY_OTP")
        .order_by(NotificationRecord.id.desc())
        .first()
    )
    assert otp_rec is not None
    valid_otp = re.search(r"OTP is (\d{6})", otp_rec.message_body).group(1)

    done = client.post(
        f"/api/v1/confirm-delivery/{session_token}/verify-and-complete",
        json={
            "otp_code": valid_otp,
            "recipient_name": "Lakshmi Receiver",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert done.status_code == 200, done.text
    assert done.json()["parcel_status"] == "DELIVERED"

    db_session.expire_all()
    final_parcel = db_session.query(Parcel).filter(Parcel.id == pid).first()
    assert final_parcel.delivery_status == ParcelStatus.DELIVERED
    assert final_parcel.sorted_by_id == env["mgr_origin"].id
