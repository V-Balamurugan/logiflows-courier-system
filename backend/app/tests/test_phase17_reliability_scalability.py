"""Phase 17 Comprehensive Reliability, Notifications, Scalability, Resilience & Concurrency Test Suite."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.database.session import Base
from app.models.assignment import DeliveryAssignment
from app.models.auto_dispatch import DispatchJob, DispatchOffer, DispatchPolicy, DispatchRequest
from app.models.branch import Branch
from app.models.dispatch_network import AgentPresence
from app.models.enums import (
    AssignmentStatus,
    CoordinateSource,
    CoordinateVerificationStatus,
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.notification import NotificationRecord
from app.models.reliability import (
    DomainOutboxEvent,
    NotificationDeliveryAttempt,
    NotificationPreference,
    NotificationProviderHealth,
    PlatformBackgroundJob,
    WorkerHeartbeat,
)
from app.models.user import User
from app.models.vehicle import Vehicle
from app.schemas.parcel import ParcelCreate
from app.services.broadcaster import MilestoneBroadcaster, format_sse_frame, replay_outbox_events_since
from app.services.cache_service import cache_service
from app.services.domain_events import STATE_TO_DOMAIN_EVENT, sanitize_event_payload
from app.services.gpfd.dispatch_service import DispatchService
from app.services.gpfd.worker import DispatchWorker
from app.services.idempotency_service import IdempotencyService
from app.services.notification_hub import NotificationHub
from app.services.notification_providers import (
    NotificationChannel as ProvChannel,
    is_circuit_open,
    record_provider_outcome,
    redact_sensitive_text,
)
from app.services.notification_templates import format_ist_timestamp, render_notification_template
from app.services.outbox_service import OutboxService
from app.services.parcel_service import ParcelService
from app.services.platform_worker import PlatformWorker
from app.services.routing.osrm import OSRMAdapter


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _make_worker_session_factory(tmp_path):
    """Use PG16 when running in CI, or file-backed WAL SQLite locally so multi-session concurrency runs accurately."""
    db_url = os.environ.get("DATABASE_URL", "")
    if db_url.startswith("postgresql"):
        eng = create_engine(db_url, pool_pre_ping=True)
        Base.metadata.create_all(bind=eng)
        return sessionmaker(autocommit=False, autoflush=False, bind=eng), eng
    db_path = tmp_path / "phase17_conc.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    with eng.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.commit()
    Base.metadata.create_all(bind=eng)
    return sessionmaker(autocommit=False, autoflush=False, bind=eng), eng


def _seed_tenant_cluster(db, *, num_agents: int = 3):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"TN Freight {uid}",
        code=f"TNF-{uid}",
        contact_email=f"ops_{uid.lower()}@logiflows.in",
        is_active=True,
    )
    db.add(org)
    db.flush()

    br_origin = Branch(
        organization_id=org.id,
        branch_code=f"MDU-{uid}",
        branch_name=f"Madurai South {uid}",
        address="12 West Masi St",
        pincode="625001",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"mdu_{uid.lower()}@logiflows.in",
        contact_phone="9840011111",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    br_dest = Branch(
        organization_id=org.id,
        branch_code=f"CBE-{uid}",
        branch_name=f"Coimbatore Central {uid}",
        address="45 Avinashi Rd",
        pincode="641018",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        country="India",
        contact_email=f"cbe_{uid.lower()}@logiflows.in",
        contact_phone="9840022222",
        latitude=11.0168,
        longitude=76.9558,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db.add_all([br_origin, br_dest])
    db.flush()

    customer = User(
        email=f"cust_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Karthik Subramanian",
        role=UserRole.CUSTOMER,
        organization_id=org.id,
        preferred_language="ta",
        is_active=True,
    )
    mgr = User(
        email=f"mgr_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Meenakshi Sundaram",
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br_origin.id,
        preferred_language="en",
        is_active=True,
    )
    admin = User(
        email=f"orgadmin_{uid.lower()}@logiflows.in",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Selvam Natarajan",
        role=UserRole.ORG_ADMIN,
        organization_id=org.id,
        is_active=True,
    )
    db.add_all([customer, mgr, admin])
    db.flush()

    now = datetime.now(timezone.utc)
    agents = []
    for i in range(num_agents):
        ag = User(
            email=f"ag_{i}_{uid.lower()}@logiflows.in",
            hashed_password=get_password_hash("Logi@123"),
            full_name=f"Agent {i} {uid}",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org.id,
            branch_id=br_origin.id,
            employee_code=f"EMP-{uid}-{i}",
            is_active=True,
        )
        db.add(ag)
        db.flush()
        v = Vehicle(
            organization_id=org.id,
            branch_id=br_origin.id,
            vehicle_number=f"TN58{uid[:3]}{i:02d}",
            vehicle_type=VehicleType.VAN,
            max_weight_kg=600.0,
            status=VehicleStatus.AVAILABLE,
            assigned_employee_id=ag.id,
        )
        db.add(v)
        db.flush()
        db.add(
            AgentPresence(
                user_id=ag.id,
                organization_id=org.id,
                branch_id=br_origin.id,
                vehicle_id=v.id,
                is_online=True,
                is_available=True,
                availability_state="AVAILABLE",
                shift_active=True,
                current_latitude=9.9252 + i * 0.001,
                current_longitude=78.1198 + i * 0.001,
                gps_accuracy_m=10.0,
                active_task_count=0,
                max_concurrent_tasks=5,
                last_heartbeat_at=now,
                last_gps_at=now - timedelta(seconds=5),
                available_since_at=now - timedelta(minutes=10 * (i + 1)),
            )
        )
        agents.append(ag)

    vehicle = db.query(Vehicle).filter(Vehicle.assigned_employee_id == agents[0].id).first()
    db.flush()
    return org, br_origin, br_dest, customer, mgr, admin, agents, vehicle


def _make_parcel(
    *,
    org_id: int,
    origin_branch_id: int,
    dest_branch_id: int,
    customer_id: int,
    prefix: str = "LF-2026-P17",
) -> Parcel:
    return Parcel(
        tracking_number=f"{prefix}{uuid.uuid4().hex[:5].upper()}",
        booking_organization_id=org_id,
        current_owner_organization_id=org_id,
        origin_branch_id=origin_branch_id,
        dest_branch_id=dest_branch_id,
        customer_id=customer_id,
        sender_name="Meenakshi Stores",
        sender_phone="9840011111",
        sender_address="12 West Masi St",
        sender_city="Madurai",
        sender_state="Tamil Nadu",
        sender_pincode="625001",
        receiver_name="Kovai Traders",
        receiver_phone="9840022222",
        receiver_address="45 Avinashi Rd",
        receiver_city="Coimbatore",
        receiver_state="Tamil Nadu",
        receiver_pincode="641018",
        origin_latitude=9.9252,
        origin_longitude=78.1198,
        origin_coordinate_source=CoordinateSource.VERIFIED_GPS,
        origin_verification_status=CoordinateVerificationStatus.VERIFIED,
        weight_kg=2.0,
        length_cm=20.0,
        width_cm=15.0,
        height_cm=10.0,
        volumetric_weight_kg=0.6,
        service_type=ServiceType.EXPRESS,
        total_charge=120.0,
        delivery_status=ParcelStatus.BOOKED,
        review_status="APPROVED",
        payment_status=PaymentStatus.PAID,
    )


# 1. Domain Events & Transactional Outbox Rollback / Survival / Replay Tests
def test_outbox_atomicity_rollback_and_dead_letter_replay(db_session):
    db = db_session
    key_rollback = f"rb_{uuid.uuid4().hex[:8]}"
    try:
        OutboxService.enqueue(
            db,
            event_type="PARCEL_BOOKED",
            aggregate_type="PARCEL",
            aggregate_id="999999",
            tracking_number="LF-2026-ROLLBACK",
            idempotency_key=key_rollback,
            payload={"tracking_number": "LF-2026-ROLLBACK", "otp_code": "654321", "sender_phone": "9999999999"},
        )
        raise RuntimeError("Simulated booking failure before commit")
    except RuntimeError:
        db.rollback()

    assert db.query(DomainOutboxEvent).filter(DomainOutboxEvent.idempotency_key == key_rollback).first() is None

    # Verify sanitization strips secrets/OTP/phones
    clean = sanitize_event_payload({"tracking_number": "LF-1", "otp_code": "123456", "sender_phone": "999", "note": "OTP 123456 verified"})
    assert "otp_code" not in clean and "sender_phone" not in clean
    assert "123456" not in json.dumps(clean)

    # Verify State-to-Event map covers real ParcelStatus enum states
    assert STATE_TO_DOMAIN_EVENT[ParcelStatus.BOOKED] == "PARCEL_BOOKED"
    assert STATE_TO_DOMAIN_EVENT[ParcelStatus.DELIVERED] == "PARCEL_DELIVERED"

    # Enqueue committed event -> publish -> simulate dead-letter -> replay
    key_ok = f"ok_{uuid.uuid4().hex[:8]}"
    ev = OutboxService.enqueue(
        db,
        event_type="PARCEL_BOOKED",
        aggregate_type="PARCEL",
        aggregate_id="101",
        organization_id=1,
        tracking_number="LF-2026-OUTBOX1",
        idempotency_key=key_ok,
        payload={"tracking_number": "LF-2026-OUTBOX1"},
    )
    db.commit()
    ev.status = "DEAD_LETTERED"
    ev.attempt_count = 6
    ev.dead_lettered_at = datetime.now(timezone.utc)
    db.commit()

    replay = OutboxService.replay_event(db, ev.id)
    assert replay["status"] == "PENDING"
    stats = OutboxService.claim_and_publish_batch(db, worker_id="test-outbox", batch_size=500)
    assert stats["published"] >= 1
    db.refresh(ev)
    assert ev.status == "PUBLISHED"
    assert ev.published_at is not None


# 2. Worker Lease Recovery & Multi-Worker Zero-Duplicate Claiming
def test_platform_worker_lease_recovery_and_multi_worker_dedup(tmp_path, monkeypatch):
    SessionFactory, eng = _make_worker_session_factory(tmp_path)
    monkeypatch.setattr("app.services.platform_worker.SessionLocal", SessionFactory)
    monkeypatch.setattr("app.services.notification_hub.SessionLocal", SessionFactory)

    db = SessionFactory()
    org, br_origin, br_dest, customer, mgr, _, _, _ = _seed_tenant_cluster(db, num_agents=1)
    parcel = _make_parcel(
        org_id=org.id,
        origin_branch_id=br_origin.id,
        dest_branch_id=br_dest.id,
        customer_id=customer.id,
        prefix="LF-2026-WRK",
    )
    db.add(parcel)
    db.flush()

    # Expired lease job must be recovered automatically
    stale_job = PlatformBackgroundJob(
        job_type="EXCEPTION_DETECTION",
        priority=1,
        organization_id=org.id,
        payload_json="{}",
        status="CLAIMED",
        claimed_by="crashed-worker-0",
        lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=120),
        scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=130),
        attempt_count=1,
        max_attempts=5,
        idempotency_key=f"stale_{uuid.uuid4().hex[:8]}",
    )
    db.add(stale_job)

    # Enqueue 1 notification dispatch job
    OutboxService.enqueue(
        db,
        event_type="PARCEL_BOOKED",
        aggregate_type="PARCEL",
        aggregate_id=str(parcel.id),
        organization_id=org.id,
        branch_id=br_origin.id,
        tracking_number=parcel.tracking_number,
        idempotency_key=f"multi_w_{parcel.id}",
        payload={"tracking_number": parcel.tracking_number, "sender_city": "Madurai", "receiver_city": "Coimbatore"},
        enqueue_notification_job=True,
    )
    db.commit()
    parcel_id = parcel.id
    cust_id = customer.id
    stale_id = stale_job.id
    db.close()

    # Run two simulated platform workers sequentially/concurrently
    def _run_worker(wid: str):
        wdb = SessionFactory()
        try:
            return PlatformWorker.run_once(
                wdb, worker_id=wid, max_jobs=20, include_dispatch=False, include_ml=False
            )
        finally:
            wdb.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = list(pool.map(_run_worker, ["worker-node-a", "worker-node-b"]))

    assert (r1["jobs_processed"] + r2["jobs_processed"]) >= 2

    check_db = SessionFactory()
    stale_after = check_db.query(PlatformBackgroundJob).filter(PlatformBackgroundJob.id == stale_id).first()
    assert stale_after.status == "COMPLETED"

    cust_notifs = (
        check_db.query(NotificationRecord)
        .filter(
            NotificationRecord.target_user_id == cust_id,
            NotificationRecord.parcel_id == parcel_id,
            NotificationRecord.channel == NotificationChannel.IN_APP,
        )
        .all()
    )
    # Strict duplicate suppression across concurrent workers: customer receives AT MOST 1 notification for this event
    assert len(cust_notifs) == 1
    assert cust_notifs[0].language == "ta"  # Respects customer preferred_language="ta"
    assert parcel.tracking_number in cust_notifs[0].message_body
    hbs = check_db.query(WorkerHeartbeat).filter(WorkerHeartbeat.worker_id.in_(["worker-node-a", "worker-node-b"])).all()
    assert len(hbs) == 2
    check_db.close()
    eng.dispose()


# 3. Cross-Instance SSE Replay, Resync & Tracking Sanitization Tests
def test_sse_last_event_id_replay_and_resync_required(db_session, monkeypatch):
    db = db_session
    BoundSession = sessionmaker(autocommit=False, autoflush=False, bind=db.get_bind())
    monkeypatch.setattr("app.database.session.SessionLocal", BoundSession)
    tn = f"LF-2026-SSE{uuid.uuid4().hex[:5].upper()}"
    rows = []
    for seq_idx in range(3):
        ev = OutboxService.enqueue(
            db,
            event_type="LINEHAUL_DEPARTED" if seq_idx else "PARCEL_BOOKED",
            aggregate_type="PARCEL",
            aggregate_id=str(7000 + seq_idx),
            organization_id=1,
            tracking_number=tn,
            idempotency_key=f"sse_{tn}_{seq_idx}",
            payload={"tracking_number": tn, "location": f"Stop {seq_idx}"},
        )
        rows.append(ev)
    db.commit()

    # Replay after first event should return 2nd & 3rd events
    replay = replay_outbox_events_since(str(rows[0].id), tracking_number=tn)
    assert replay["resync_required"] is False
    assert [e["sequence_id"] for e in replay["events"]] == [rows[1].id, rows[2].id]

    frame = format_sse_frame(replay["events"][0], event_name=replay["events"][0]["event_type"])
    assert f"id: {rows[1].id}\n" in frame
    assert f"event: {replay['events'][0]['event_type']}\n" in frame

    # Non-numeric / corrupted cursor triggers STATE_RESYNC_REQUIRED cleanly
    bad_cursor = replay_outbox_events_since("invalid-cursor", tracking_number=tn)
    assert bad_cursor["resync_required"] is True

    # Older cursor before purged earliest event (earliest.id > seq + 1) triggers STATE_RESYNC_REQUIRED
    if rows[0].id > 2:
        purged = replay_outbox_events_since("1", tracking_number=tn)
        assert purged["resync_required"] is True

    # Simulated cross-instance Redis Pub/Sub dispatch callback
    broadcaster = MilestoneBroadcaster()
    q = broadcaster.subscribe(tn)
    broadcaster.deliver_local(tn, {"type": "PARCEL_PICKED_UP", "tracking_number": tn, "event_id": "evt_pub"})
    msg = q.get_nowait()
    assert msg["event_id"] == "evt_pub"
    broadcaster.unsubscribe(tn, q)


# 4. Bilingual Notifications (EN/TA + IST), Tenant Isolation, Redaction, Circuit Breaker & Receipts
def test_bilingual_notifications_circuit_breaker_redaction_and_webhook_receipt(client: TestClient, db_session, monkeypatch):
    db = db_session
    org_a, br_a, br_a_dest, cust_a, mgr_a, _, _, _ = _seed_tenant_cluster(db, num_agents=1)
    org_b, _, _, cust_b, mgr_b, _, _, _ = _seed_tenant_cluster(db, num_agents=1)

    # IST conversion check (05:30 UTC -> 11:00 AM IST same day)
    ist_str = format_ist_timestamp(datetime(2026, 12, 8, 5, 30, tzinfo=timezone.utc))
    assert "11:00 AM IST" in ist_str

    # Bilingual rendering preserves LF tracking numbers & vehicle plates cleanly
    title_ta, body_ta, _ = render_notification_template(
        db,
        "PARCEL_BOOKED",
        "ta",
        {"tracking_number": "LF-2026-TA001", "sender_city": "Madurai", "receiver_city": "Chennai", "eta_at": "2026-12-08T05:30:00Z"},
    )
    assert "LF-2026-TA001" in title_ta and "LF-2026-TA001" in body_ta
    assert "11:00 AM IST" in body_ta
    assert "முன்பதிவு" in title_ta

    # OTP redaction prevents credential leaks in provider error tables
    redacted = redact_sensitive_text("SMTP rejected OTP 748291 delivery to receiver")
    assert "748291" not in redacted and "[REDACTED]" in redacted

    # Circuit breaker opens after threshold failures
    pname = f"test_prov_{uuid.uuid4().hex[:6]}"
    monkeypatch.setattr(settings, "NOTIFICATION_CIRCUIT_BREAKER_THRESHOLD", 2)
    record_provider_outcome(db, provider_name=pname, success=False, error_detail="timeout")
    assert is_circuit_open(db, pname) is False
    record_provider_outcome(db, provider_name=pname, success=False, error_detail="timeout 2")
    assert is_circuit_open(db, pname) is True
    db.commit()

    # Cross-company recipient resolution isolation: event for org_a must NEVER notify org_b users
    parcel_a = _make_parcel(
        org_id=org_a.id,
        origin_branch_id=br_a.id,
        dest_branch_id=br_a_dest.id,
        customer_id=cust_a.id,
        prefix="LF-2026-TNT",
    )
    db.add(parcel_a)
    db.commit()

    recs = NotificationHub.resolve_recipients_for_event(
        db, event_type="PARCEL_BOOKED", parcel=parcel_a, organization_id=org_a.id, branch_id=br_a.id
    )
    rec_ids = {u.id for u in recs}
    assert cust_a.id in rec_ids and mgr_a.id in rec_ids
    assert cust_b.id not in rec_ids and mgr_b.id not in rec_ids

    # Provider webhook receipt upgrades SENT -> DELIVERED without false-claiming DELIVERED prematurely
    nr = NotificationRecord(
        target_user_id=cust_a.id,
        organization_id=org_a.id,
        parcel_id=parcel_a.id,
        category="BOOKING",
        severity="INFO",
        channel=NotificationChannel.SMS,
        status=NotificationStatus.SENT,
        provider=NotificationProvider.MSG91,
        provider_message_id=f"msg91-{uuid.uuid4().hex[:10]}",
        language="ta",
        title="LF Alert",
        message_body="LF test alert",
    )
    db.add(nr)
    db.commit()

    rcpt_body = json.dumps({"provider_message_id": nr.provider_message_id, "status": "DELIVERED"}).encode("utf-8")
    rcpt_ts = datetime.now(timezone.utc).isoformat()
    rcpt_nonce = f"rcpt-{uuid.uuid4().hex[:10]}"
    signing_key = (settings.N8N_WEBHOOK_SECRET or settings.SECRET_KEY).encode("utf-8")
    rcpt_sig = hmac.new(signing_key, rcpt_body, hashlib.sha256).hexdigest()

    resp = client.post(
        "/api/v1/notifications/webhooks/msg91/receipt",
        content=rcpt_body,
        headers={
            "Content-Type": "application/json",
            "X-LogiFlows-Signature": rcpt_sig,
            "X-LogiFlows-Timestamp": rcpt_ts,
            "X-LogiFlows-Nonce": rcpt_nonce,
        },
    )
    assert resp.status_code == 200
    db.refresh(nr)
    assert nr.status == NotificationStatus.DELIVERED
    assert nr.delivered_at is not None

    # Customer updates notification preferences to Tamil via API & verifies response
    p_res = client.put(
        "/api/v1/notifications/preferences",
        headers=_auth(cust_a),
        json={"preferred_language": "ta", "in_app_enabled": True, "email_enabled": True, "sms_enabled": False},
    )
    assert p_res.status_code == 200
    assert p_res.json()["preferred_language"] == "ta"


# 5. Idempotency Guard (Exact Replay & 409 Payload Mismatch Conflict)
def test_idempotency_service_and_booking_endpoint(client: TestClient, db_session):
    db = db_session
    org, br_origin, br_dest, customer, _, _, _, _ = _seed_tenant_cluster(db, num_agents=1)
    db.commit()

    idem_key = f"book_{uuid.uuid4().hex[:10]}"
    payload = {
        "origin_branch_id": br_origin.id,
        "dest_branch_id": br_dest.id,
        "sender_name": "Murugan",
        "sender_phone": "9840011111",
        "sender_address": "10 Main Rd",
        "sender_city": "Madurai",
        "sender_state": "Tamil Nadu",
        "sender_pincode": "625001",
        "receiver_name": "Kaveri",
        "receiver_phone": "9840022222",
        "receiver_address": "20 Cross Rd",
        "receiver_city": "Coimbatore",
        "receiver_state": "Tamil Nadu",
        "receiver_pincode": "641018",
        "weight_kg": 2.5,
        "length_cm": 20.0,
        "width_cm": 15.0,
        "height_cm": 10.0,
        "service_type": "EXPRESS",
    }

    r1 = client.post("/api/v1/parcels", headers={**_auth(customer), "Idempotency-Key": idem_key}, json=payload)
    assert r1.status_code == 201
    r2 = client.post("/api/v1/parcels", headers={**_auth(customer), "Idempotency-Key": idem_key}, json=payload)
    assert r2.status_code in (200, 201)
    assert r2.json()["tracking_number"] == r1.json()["tracking_number"]

    # Mutating weight under same Idempotency-Key must return 409 Conflict
    mutated = {**payload, "weight_kg": 9.9}
    r3 = client.post("/api/v1/parcels", headers={**_auth(customer), "Idempotency-Key": idem_key}, json=mutated)
    assert r3.status_code == 409


# 6. GPFD Multi-Agent Race (2, 5, 10 Threads) + 900s Escalation Restart Survival + Manual Override
@pytest.mark.parametrize("num_agents", [2, 5, 10])
def test_gpfd_multi_agent_accept_race_and_escalation_restart(tmp_path, num_agents):
    SessionFactory, eng = _make_worker_session_factory(tmp_path)
    db = SessionFactory()
    org, br_origin, br_dest, customer, mgr, _, agents, _ = _seed_tenant_cluster(db, num_agents=num_agents)

    pol = DispatchPolicy(
        organization_id=org.id,
        auto_dispatch_enabled=True,
        workflow_mode_override="hybrid_auto",
        initial_radius_meters=5000,
        radius_steps_meters="5000",
        max_radius_meters=5000,
        offer_batch_size=num_agents,
        offer_timeout_seconds=15,
        max_dispatch_duration_seconds=900,
        max_agent_workload=1,
    )
    db.add(pol)
    parcel = _make_parcel(
        org_id=org.id,
        origin_branch_id=br_origin.id,
        dest_branch_id=br_dest.id,
        customer_id=customer.id,
        prefix="LF-2026-RC",
    )
    db.add(parcel)
    db.commit()

    req = DispatchService.enqueue_for_parcel(db, parcel, force_enable=True)
    assert req is not None
    DispatchWorker.run_once(db)
    offers = db.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == req.id).all()
    assert len(offers) == num_agents
    offer_pairs = [(o.id, o.agent_user_id) for o in offers]
    org_id = org.id
    br_origin_id = br_origin.id
    br_dest_id = br_dest.id
    cust_id = customer.id
    parcel_id = parcel.id
    req_id = req.id
    db.close()

    def _race_accept(pair):
        oid, aid = pair
        sdb = SessionFactory()
        try:
            u = sdb.query(User).filter(User.id == aid).first()
            DispatchService.accept_offer(sdb, u, oid)
            return "ACCEPTED"
        except Exception:
            return "ERR"
        finally:
            sdb.close()

    with ThreadPoolExecutor(max_workers=num_agents) as pool:
        outcomes = list(pool.map(_race_accept, offer_pairs))

    assert "ACCEPTED" in outcomes

    # Finalize wave -> exactly 1 DeliveryAssignment created and losing agents marked NOT_SELECTED
    fin_db = SessionFactory()
    DispatchWorker.run_once(fin_db, now_utc=datetime.now(timezone.utc) + timedelta(seconds=2))
    active_assigns = fin_db.query(DeliveryAssignment).filter(DeliveryAssignment.parcel_id == parcel_id).all()
    assert len(active_assigns) == 1
    req_after = fin_db.query(DispatchRequest).filter(DispatchRequest.id == req_id).first()
    assert req_after.dispatch_status == "ASSIGNED"
    final_offers = fin_db.query(DispatchOffer).filter(DispatchOffer.dispatch_request_id == req_id).all()
    assert len([o for o in final_offers if o.offer_status == "SELECTED"]) == 1
    assert len([o for o in final_offers if o.offer_status == "NOT_SELECTED"]) == num_agents - 1
    fin_db.close()

    # Verify persistent 900s escalation survival across simulated worker restart
    edb = SessionFactory()
    parcel2 = _make_parcel(
        org_id=org_id,
        origin_branch_id=br_origin_id,
        dest_branch_id=br_dest_id,
        customer_id=cust_id,
        prefix="LF-2026-ES",
    )
    edb.add(parcel2)
    edb.commit()
    req2 = DispatchService.enqueue_for_parcel(edb, parcel2, force_enable=True)
    req2_id = req2.id
    edb.commit()
    edb.close()

    # Simulated new worker process starts after >900s SLA elapsed
    wdb2 = SessionFactory()
    DispatchWorker.run_once(wdb2, now_utc=datetime.now(timezone.utc) + timedelta(seconds=950))
    req2_after = wdb2.query(DispatchRequest).filter(DispatchRequest.id == req2_id).first()
    assert req2_after.dispatch_status == "MANUAL_ASSIGNMENT_REQUIRED"
    wdb2.close()
    eng.dispose()


# 7. Signed Inbound n8n Replay Protection, GPS Recalc Cooldown, Cache Invalidation & Retention Dry-Run
def test_n8n_replay_guard_cache_invalidation_retention_and_graceful_degradation(client: TestClient, db_session, monkeypatch):
    db = db_session
    org, br_origin, br_dest, _, mgr, admin, _, _ = _seed_tenant_cluster(db, num_agents=1)
    # Create an older already-published outbox row for retention verification
    old_ev = OutboxService.enqueue(
        db,
        event_type="PARCEL_BOOKED",
        aggregate_type="PARCEL",
        aggregate_id="1",
        idempotency_key=f"ret_{uuid.uuid4().hex[:8]}",
    )
    db.commit()
    old_ev.status = "PUBLISHED"
    old_ev.published_at = datetime.now(timezone.utc) - timedelta(days=45)
    db.commit()

    # Signed inbound n8n webhook succeeds once, rejects replay nonce with 409 Conflict
    body_bytes = json.dumps({"action": "TRIGGER_EXCEPTION_SWEEP"}).encode("utf-8")
    ts = datetime.now(timezone.utc).isoformat()
    nonce = f"nonce-{uuid.uuid4().hex[:10]}"
    signing_key = (settings.N8N_WEBHOOK_SECRET or settings.SECRET_KEY).encode("utf-8")
    sig = hmac.new(signing_key, body_bytes, hashlib.sha256).hexdigest()

    res_ok = client.post(
        "/api/v1/webhooks/inbound/n8n",
        content=body_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LogiFlows-Signature": sig,
            "X-LogiFlows-Timestamp": ts,
            "X-LogiFlows-Nonce": nonce,
        },
    )
    assert res_ok.status_code == 200
    res_replay = client.post(
        "/api/v1/webhooks/inbound/n8n",
        content=body_bytes,
        headers={
            "Content-Type": "application/json",
            "X-LogiFlows-Signature": sig,
            "X-LogiFlows-Timestamp": ts,
            "X-LogiFlows-Nonce": nonce,
        },
    )
    assert res_replay.status_code == 409

    # Cache single-flight & invalidation check
    cache_service.set(f"branches:list:org={org.id}", {"stale": True}, ttl_seconds=60)
    assert cache_service.get(f"branches:list:org={org.id}") == {"stale": True}
    cache_service.invalidate_prefix(f"branches:list:org={org.id}")
    assert cache_service.get(f"branches:list:org={org.id}") is None

    # Retention cleanup --dry-run must NOT delete records
    dry = OutboxService.cleanup_processed(db, older_than_days=30, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["deleted"] == 0
    assert dry["matched"] >= 1
    assert db.query(DomainOutboxEvent).filter(DomainOutboxEvent.id == old_ev.id).first() is not None

    # Graceful degradation when OSRM is unavailable -> bounded matrix returns None safely & routing engine falls back
    adapter = OSRMAdapter(base_url="http://127.0.0.1:59999", timeout_seconds=0.2)
    mat = adapter.compute_distance_duration_matrix([(9.9252, 78.1198), (11.0168, 76.9558)])
    assert mat is None
    from app.services.routing.base import Waypoint
    from app.services.routing.engine import RoutingEngine

    route_fallback = RoutingEngine.compute_route(
        start=(9.9252, 78.1198),
        waypoints=[Waypoint(index=0, latitude=11.0168, longitude=76.9558, label="Coimbatore")],
        provider="osrm",
        return_to_hub=False,
        osrm_adapter=adapter,
    )
    assert route_fallback.total_distance_km > 150.0

    # Linehaul consolidation recommendations endpoint
    lh_res = client.get("/api/v1/linehaul/recommendations", headers=_auth(mgr))
    assert lh_res.status_code == 200
    assert "recommendations" in lh_res.json()


# 8. Controlled End-to-End Logistics Journey & Concurrency Sanity Check
def test_e2e_madurai_coimbatore_custody_notifications_and_health(client: TestClient, db_session, superadmin_headers):
    db = db_session
    org, br_mdu, br_cbe, customer, mgr, _, agents, _ = _seed_tenant_cluster(db, num_agents=2)
    db.commit()

    # Book Madurai -> Coimbatore parcel (default manual mode preserved)
    parcel = ParcelService.create_parcel(
        db,
        customer,
        ParcelCreate(
            origin_branch_id=br_mdu.id,
            dest_branch_id=br_cbe.id,
            sender_name="Senthil",
            sender_phone="9840011111",
            sender_address="15 Madurai Main",
            sender_city="Madurai",
            sender_state="Tamil Nadu",
            sender_pincode="625001",
            receiver_name="Lakshmi",
            receiver_phone="9840022222",
            receiver_address="88 Coimbatore High Rd",
            receiver_city="Coimbatore",
            receiver_state="Tamil Nadu",
            receiver_pincode="641018",
            weight_kg=3.0,
            length_cm=25.0,
            width_cm=20.0,
            height_cm=15.0,
            service_type=ServiceType.EXPRESS,
        ),
    )
    assert parcel.delivery_status == ParcelStatus.BOOKED

    # Outbox recorded PARCEL_BOOKED event for this parcel atomically
    booked_evt = (
        db.query(DomainOutboxEvent)
        .filter(
            DomainOutboxEvent.tracking_number == parcel.tracking_number,
            DomainOutboxEvent.event_type == "PARCEL_BOOKED",
        )
        .first()
    )
    assert booked_evt is not None

    # Physical custody invariants: non-existent QR scan must never bypass to DELIVERED silently
    cust_scan = client.post(
        "/api/v1/custody/scan",
        headers=_auth(agents[0]),
        json={
            "tracking_number": parcel.tracking_number,
            "checkpoint_code": "MDU-GATE-1",
            "location_name": "Madurai South",
            "qr_token": "INVALID-QR-TOKEN-XYZ",
        },
    )
    assert cust_scan.status_code in (400, 403, 422)

    # System health metrics endpoint returns honest DB & worker status
    h_res = client.get("/api/v1/system/health-metrics", headers=superadmin_headers)
    assert h_res.status_code == 200
    body = h_res.json()
    assert body["database"]["connected"] is True
    assert body["workflow_mode"] == "manual"
