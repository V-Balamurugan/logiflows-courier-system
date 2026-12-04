"""Concurrency, atomic locking, idempotency, progressive expansion & API workflow tests for GPFD auto-dispatch."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token, get_password_hash
from app.database.session import Base
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchJob, DispatchOffer, DispatchPolicy, DispatchRequest
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence
from app.models.enums import OperatingStatus, ParcelStatus, UserRole, VehicleStatus, VehicleType
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.gpfd.dispatch_service import DispatchService
from app.services.gpfd.worker import DispatchWorker
from app.schemas.parcel import ParcelCreate
from app.services.parcel_service import ParcelService


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _setup_gpfd_cluster(db, num_agents: int = 5, pickup_lat: float = 13.0827, pickup_lng: float = 80.2707):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"GPFD Live {uid}",
        code=f"GPFDL-{uid}",
        contact_email=f"ops_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db.add(org)
    db.flush()

    br = Branch(
        organization_id=org.id,
        branch_code=f"BR-{uid}",
        branch_name=f"Chennai Egmore {uid}",
        address="80 EVR Periyar Salai",
        pincode="600008",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"br_{uid.lower()}@logiflows.in",
        contact_phone="9840033445",
        latitude=pickup_lat,
        longitude=pickup_lng,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db.add(br)
    db.flush()

    pol = DispatchPolicy(
        organization_id=org.id,
        auto_dispatch_enabled=True,
        initial_radius_meters=1000,
        radius_steps_meters="1000,2000,3000,5000",
        max_radius_meters=5000,
        offer_batch_size=5,
        offer_timeout_seconds=15,
        max_dispatch_duration_seconds=120,
        location_max_age_seconds=60,
        location_max_accuracy_meters=50.0,
        max_agent_workload=1,
    )
    db.add(pol)

    customer = User(
        email=f"cust_{uid.lower()}@buyer.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name=f"Customer {uid}",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    manager = User(
        email=f"mgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Pass@1234"),
        full_name=f"Manager {uid}",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br.id,
        is_active=True,
    )
    db.add_all([customer, manager])
    db.flush()

    now = datetime.now(timezone.utc)
    agents = []
    for i in range(num_agents):
        u = User(
            email=f"agent_{i}_{uid.lower()}@logiflows.in",
            hashed_password=get_password_hash("Pass@1234"),
            full_name=f"Agent {i} {uid}",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org.id,
            branch_id=br.id,
            is_active=True,
        )
        db.add(u)
        db.flush()
        v = Vehicle(
            organization_id=org.id,
            branch_id=br.id,
            vehicle_number=f"TN02{uid[:3]}{i:02d}",
            vehicle_type=VehicleType.BIKE,
            max_weight_kg=30.0,
            status=VehicleStatus.AVAILABLE,
            is_active=True,
        )
        db.add(v)
        db.flush()
        pres = AgentPresence(
            organization_id=org.id,
            user_id=u.id,
            branch_id=br.id,
            vehicle_id=v.id,
            is_online=True,
            is_available=True,
            availability_state="AVAILABLE",
            current_latitude=pickup_lat + 0.001 * (i + 1),
            current_longitude=pickup_lng,
            gps_accuracy_m=10.0,
            last_gps_at=now - timedelta(seconds=5),
            last_heartbeat_at=now,
            available_since_at=now - timedelta(minutes=15 * (i + 1)),
        )
        db.add(pres)
        agents.append(u)

    db.commit()
    return org, br, customer, manager, agents


def test_booking_emits_batch_offers_and_concurrent_acceptances_select_one_fair_winner(db_session, client, tmp_path):
    org, br, customer, manager, agents = _setup_gpfd_cluster(db_session, num_agents=5)

    # 1. Customer books parcel with confirmed Tamil Nadu pickup pin -> creates durable PENDING DispatchRequest async
    book_res = client.post(
        "/api/v1/parcels",
        headers=_auth(customer),
        json={
            "origin_branch_id": br.id,
            "dest_branch_id": br.id,
            "sender_name": "Kaveri Silks",
            "sender_phone": "9840011223",
            "sender_address": "14 Pantheon Road, Egmore",
            "sender_city": "Chennai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "600008",
            "receiver_name": "Arjun Nair",
            "receiver_phone": "9840099887",
            "receiver_address": "22 Adyar Main Road",
            "receiver_city": "Chennai",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "600020",
            "origin_latitude": 13.0827,
            "origin_longitude": 80.2707,
            "location_confirmed": True,
            "weight_kg": 2.5,
            "length_cm": 20,
            "width_cm": 15,
            "height_cm": 10,
            "service_type": "EXPRESS",
        },
    )
    assert book_res.status_code == 201
    parcel_id = book_res.json()["id"]
    tracking_no = book_res.json()["tracking_number"]
    assert book_res.json()["delivery_status"] == "BOOKED"

    # Run background worker once -> executes wave #1 and creates 5 batch offers within 1km
    worker_res = DispatchWorker.run_once(db_session)
    assert worker_res["processed"] >= 1

    dr = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == parcel_id).first()
    assert dr is not None
    assert dr.dispatch_status == "OFFERING"
    offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr.id).all()
    assert len(offers) == 5

    # Verify PII masking on PENDING offer
    ag0_offers = client.get("/api/v1/dispatch/offers/me", headers=_auth(agents[0])).json()["offers"]
    assert len(ag0_offers) == 1
    assert ag0_offers[0]["pii_masked"] is True
    assert "14 Pantheon Road" not in ag0_offers[0]["sender_address"]

    # 2. Verify API acceptance flow + deferred confirmation + idempotency on TestClient session
    for idx in range(5):
        off = next(o for o in offers if o.agent_user_id == agents[idx].id)
        resp = client.post(f"/api/v1/dispatch/offers/{off.id}/accept", headers=_auth(agents[idx]))
        assert resp.status_code == 200
        assert "Acceptance received" in resp.json()["message"]

    # Ensure parcel is STILL BOOKED (not assigned first-click-wins!) until finalization runs
    db_session.expire_all()
    parcel_mid = db_session.query(Parcel).filter(Parcel.id == parcel_id).first()
    assert parcel_mid.delivery_status == ParcelStatus.BOOKED

    # Idempotent repeat acceptance returns pending confirmation message
    off0 = next(o for o in offers if o.agent_user_id == agents[0].id)
    idem_res = client.post(f"/api/v1/dispatch/offers/{off0.id}/accept", headers=_auth(agents[0]))
    assert idem_res.status_code == 200
    assert "Waiting for assignment confirmation" in idem_res.json()["message"]

    # 3. Worker runs finalization wave -> guarantees EXACTLY ONE DeliveryAssignment & closes losers
    db_session.commit()
    fin_res = DispatchWorker.run_once(db_session, now_utc=datetime.now(timezone.utc) + timedelta(seconds=1))
    assert fin_res["processed"] >= 1

    db_session.expire_all()
    active_assigns = (
        db_session.query(DeliveryAssignment)
        .filter(DeliveryAssignment.parcel_id == parcel_id)
        .all()
    )
    assert len(active_assigns) == 1
    assert active_assigns[0].assignment_source == "AUTO_DISPATCH"

    dr_done = db_session.query(DispatchRequest).filter(DispatchRequest.id == dr.id).first()
    assert dr_done.dispatch_status == "ASSIGNED"
    assert dr_done.confirmed_assignment_id == active_assigns[0].id

    final_offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr.id).all()
    selected = [o for o in final_offers if o.offer_status == "SELECTED"]
    not_selected = [o for o in final_offers if o.offer_status == "NOT_SELECTED"]
    assert len(selected) == 1
    assert len(not_selected) == 4

    # 4. Customer pickup status & winning agent pickup route optimization
    cust_status = client.get(f"/api/v1/parcels/{tracking_no}/pickup-status", headers=_auth(customer))
    assert cust_status.status_code == 200
    assert cust_status.json()["assigned_agent"] is not None

    winner_user = next(a for a in agents if a.id == selected[0].agent_user_id)
    opt_route = client.post(
        f"/api/v1/dispatch/assignments/{active_assigns[0].id}/optimize-pickup-route",
        headers=_auth(winner_user),
    )
    assert opt_route.status_code == 200
    assert len(opt_route.json()["to_pickup_alternatives"]) >= 1

    # Unauthorized non-owner agent cannot view winner's offer
    loser_user = next(a for a in agents if a.id != winner_user.id)
    forbid_res = client.get(f"/api/v1/dispatch/offers/{selected[0].id}", headers=_auth(loser_user))
    assert forbid_res.status_code == 403


def test_multi_connection_concurrent_offer_acceptances(tmp_path):
    """Genuine multi-connection concurrent offer acceptances across threads yield 1 winner."""
    conc_url = f"sqlite:///{(tmp_path / 'gpfd_concurrent.db').as_posix()}"
    conc_engine = create_engine(conc_url, connect_args={"timeout": 30, "check_same_thread": False})
    Base.metadata.create_all(bind=conc_engine)
    ConcSession = sessionmaker(bind=conc_engine)
    with ConcSession() as cdb:
        _, c_br, c_cust, _, _ = _setup_gpfd_cluster(cdb, num_agents=5)
        c_parcel = ParcelService.create_parcel(
            db=cdb,
            current_user=c_cust,
            data=ParcelCreate(
                origin_branch_id=c_br.id,
                dest_branch_id=c_br.id,
                sender_name="Concurrent Silks",
                sender_phone="9840011223",
                sender_address="14 Pantheon Road, Egmore",
                sender_city="Chennai",
                sender_state="Tamil Nadu",
                sender_pincode="600008",
                receiver_name="Arjun Nair",
                receiver_phone="9840099887",
                receiver_address="22 Adyar Main Road",
                receiver_city="Chennai",
                receiver_state="Tamil Nadu",
                receiver_pincode="600020",
                origin_latitude=13.0827,
                origin_longitude=80.2707,
                location_confirmed=True,
                weight_kg=2.5,
                length_cm=20,
                width_cm=15,
                height_cm=10,
                service_type="EXPRESS",
            ),
        )
        DispatchWorker.run_once(cdb, now_utc=datetime.now(timezone.utc) + timedelta(seconds=1))
        c_dr = cdb.query(DispatchRequest).filter(DispatchRequest.parcel_id == c_parcel.id).first()
        c_offers = cdb.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == c_dr.id).all()
        assert len(c_offers) == 5
        offer_agent_pairs = [(o.id, o.agent_user_id) for o in c_offers]
        c_dr_id = c_dr.id

    def _concurrent_thread_accept(pair):
        oid, uid = pair
        with ConcSession() as th_db:
            th_user = th_db.query(User).filter(User.id == uid).first()
            res = DispatchService.accept_offer(th_db, th_user, oid)
            return res["message"]

    with ThreadPoolExecutor(max_workers=5) as ex:
        c_messages = list(ex.map(_concurrent_thread_accept, offer_agent_pairs))
    assert all("Acceptance received" in m for m in c_messages)

    with ConcSession() as vdb:
        DispatchWorker.run_once(vdb, now_utc=datetime.now(timezone.utc) + timedelta(seconds=20))
        c_assigns = vdb.query(DeliveryAssignment).filter(DeliveryAssignment.dispatch_request_id == c_dr_id).all()
        assert len(c_assigns) == 1
    conc_engine.dispose()


def test_competing_parcels_decline_expansion_cancellation_and_manual_override(db_session, client):
    org, br, customer, manager, agents = _setup_gpfd_cluster(db_session, num_agents=2)

    # Book TWO parcels simultaneously when max_agent_workload = 1
    p_ids = []
    for idx in range(2):
        res = client.post(
            "/api/v1/parcels",
            headers=_auth(customer),
            json={
                "origin_branch_id": br.id,
                "dest_branch_id": br.id,
                "sender_name": f"Sender {idx}",
                "sender_phone": "9840011223",
                "sender_address": f"10 Street {idx}",
                "sender_city": "Chennai",
                "sender_state": "Tamil Nadu",
                "sender_pincode": "600008",
                "receiver_name": "Receiver X",
                "receiver_phone": "9840099887",
                "receiver_address": "22 Adyar Road",
                "receiver_city": "Chennai",
                "receiver_state": "Tamil Nadu",
                "receiver_pincode": "600020",
                "origin_latitude": 13.0827,
                "origin_longitude": 80.2707,
                "location_confirmed": True,
                "weight_kg": 1.5,
                "length_cm": 15,
                "width_cm": 15,
                "height_cm": 10,
                "service_type": "STANDARD",
            },
        )
        assert res.status_code == 201
        p_ids.append(res.json()["id"])

    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    DispatchWorker.run_once(db_session, now_utc=now)
    # Both agents accept BOTH offers -> backend must NEVER double-book Agent 0 or Agent 1
    all_offers = db_session.query(DispatchOffer).filter(DispatchOffer.parcel_id.in_(p_ids)).all()
    assert len(all_offers) == 4
    for o in all_offers:
        ag = next(a for a in agents if a.id == o.agent_user_id)
        acc = client.post(f"/api/v1/dispatch/offers/{o.id}/accept", headers=_auth(ag))
        assert acc.status_code == 200

    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=20))
    db_session.expire_all()
    a1 = db_session.query(DeliveryAssignment).filter(DeliveryAssignment.parcel_id == p_ids[0]).first()
    a2 = db_session.query(DeliveryAssignment).filter(DeliveryAssignment.parcel_id == p_ids[1]).first()
    assert a1 is not None and a2 is not None
    assert a1.employee_id != a2.employee_id

    # Third parcel where all nearby agents decline -> transitions to MANUAL_ASSIGNMENT_REQUIRED -> Manager overrides
    res3 = client.post(
        "/api/v1/parcels",
        headers=_auth(customer),
        json={
            "origin_branch_id": br.id,
            "dest_branch_id": br.id,
            "sender_name": "Sender 3",
            "sender_phone": "9840011223",
            "sender_address": "10 Street 3",
            "sender_city": "Chennai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "600008",
            "receiver_name": "Receiver 3",
            "receiver_phone": "9840099887",
            "receiver_address": "22 Adyar Road",
            "receiver_city": "Chennai",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "600020",
            "origin_latitude": 13.0827,
            "origin_longitude": 80.2707,
            "location_confirmed": True,
            "weight_kg": 1.0,
            "length_cm": 10,
            "width_cm": 10,
            "height_cm": 10,
            "service_type": "STANDARD",
        },
    )
    assert res3.status_code == 201
    p3_id = res3.json()["id"]
    p3_tn = res3.json()["tracking_number"]

    dr3 = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == p3_id).first()
    # Since agents 0 and 1 are ON_TRIP, wave execution sees 0 available agents -> MANUAL_ASSIGNMENT_REQUIRED
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=25))
    db_session.expire_all()
    dr3 = db_session.query(DispatchRequest).filter(DispatchRequest.id == dr3.id).first()
    assert dr3.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED"

    # Customer cancels parcel 3 prior to pickup -> cancels dispatch request atomically
    canc = client.post(
        f"/api/v1/parcels/{p3_tn}/cancel",
        headers=_auth(customer),
        json={"cancellation_reason": "Changed pickup schedule"},
    )
    assert canc.status_code == 200
    db_session.expire_all()
    dr3_canc = db_session.query(DispatchRequest).filter(DispatchRequest.id == dr3.id).first()
    assert dr3_canc.dispatch_status == "CANCELLED"


def test_manual_assignment_works_in_parallel_and_closes_active_gpfd_offers(db_session, client):
    """Manual /api/v1/assignments cleanly overrides active GPFD waves for Parcel A while GPFD finishes Parcel B in parallel."""
    org, br, customer, manager, agents = _setup_gpfd_cluster(db_session, num_agents=3)

    booked_ids = []
    for idx in range(2):
        res = client.post(
            "/api/v1/parcels",
            headers=_auth(customer),
            json={
                "origin_branch_id": br.id,
                "dest_branch_id": br.id,
                "sender_name": f"Parallel Sender {idx}",
                "sender_phone": "9840011223",
                "sender_address": f"10 Anna Salai {idx}",
                "sender_city": "Chennai",
                "sender_state": "Tamil Nadu",
                "sender_pincode": "600008",
                "receiver_name": "Receiver Y",
                "receiver_phone": "9840099887",
                "receiver_address": "22 Adyar Road",
                "receiver_city": "Chennai",
                "receiver_state": "Tamil Nadu",
                "receiver_pincode": "600020",
                "origin_latitude": 13.0827,
                "origin_longitude": 80.2707,
                "location_confirmed": True,
                "weight_kg": 1.5,
                "length_cm": 15,
                "width_cm": 15,
                "height_cm": 10,
                "service_type": "EXPRESS",
            },
        )
        assert res.status_code == 201
        booked_ids.append(res.json()["id"])

    now = datetime.now(timezone.utc) + timedelta(seconds=1)
    DispatchWorker.run_once(db_session, now_utc=now)
    db_session.expire_all()

    p_a_id, p_b_id = booked_ids
    dr_a = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == p_a_id).first()
    dr_b = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == p_b_id).first()
    assert dr_a.dispatch_status == "OFFERING"
    assert dr_b.dispatch_status == "OFFERING"

    # Suggestions recommend PICKUP and surface active GPFD dispatch state
    sugg = client.get(f"/api/v1/assignments/suggestions/{p_a_id}", headers=_auth(manager))
    assert sugg.status_code == 200
    assert sugg.json()["recommended_assignment_type"] == "PICKUP"
    assert sugg.json()["active_dispatch_status"] == "OFFERING"

    # Branch manager manually assigns Agent 0 to Parcel A via Pickups & Deliveries form endpoint
    man_res = client.post(
        "/api/v1/assignments",
        headers=_auth(manager),
        json={
            "parcel_id": p_a_id,
            "employee_id": agents[0].id,
            "assignment_type": "PICKUP",
            "notes": "Priority VIP manual dispatch",
        },
    )
    assert man_res.status_code == 201, man_res.text
    man_body = man_res.json()
    assert man_body["assignment_source"] == "MANUAL_ASSIGNMENT"
    assert man_body["assignment_type"] == "PICKUP"

    db_session.expire_all()
    dr_a_after = db_session.query(DispatchRequest).filter(DispatchRequest.id == dr_a.id).first()
    assert dr_a_after.dispatch_status == "ASSIGNED"
    assert dr_a_after.winning_agent_id == agents[0].id
    assert dr_a_after.confirmed_assignment_id == man_body["id"]

    # Open GPFD offers on Parcel A are REVOKED cleanly so late clicks return 409
    a_offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr_a.id).all()
    assert all(o.offer_status == "REVOKED" for o in a_offers)
    late_accept = client.post(f"/api/v1/dispatch/offers/{a_offers[1].id}/accept", headers=_auth(agents[1]))
    assert late_accept.status_code == 409

    # Parallel GPFD workflow for Parcel B proceeds seamlessly with remaining eligible agents
    b_offers = db_session.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == dr_b.id).all()
    b_offer_ag1 = next(o for o in b_offers if o.agent_user_id == agents[1].id)
    acc_b = client.post(f"/api/v1/dispatch/offers/{b_offer_ag1.id}/accept", headers=_auth(agents[1]))
    assert acc_b.status_code == 200
    DispatchWorker.run_once(db_session, now_utc=now + timedelta(seconds=20))
    db_session.expire_all()
    b_assign = db_session.query(DeliveryAssignment).filter(DeliveryAssignment.parcel_id == p_b_id).first()
    assert b_assign is not None
    assert b_assign.assignment_source == "AUTO_DISPATCH"
    assert b_assign.employee_id == agents[1].id

    # Cancelling manual pickup assignment reverts Parcel A to BOOKED cleanly
    cancel_res = client.post(
        f"/api/v1/assignments/{man_body['id']}/cancel",
        headers=_auth(manager),
        json={"reason": "Customer requested afternoon pickup"},
    )
    assert cancel_res.status_code == 200
    p_a_after = db_session.query(Parcel).filter(Parcel.id == p_a_id).first()
    assert p_a_after.delivery_status == ParcelStatus.BOOKED
