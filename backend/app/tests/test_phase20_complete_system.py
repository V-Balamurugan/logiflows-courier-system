"""Comprehensive Phase 20 Local Complete System Tests:
Covers Address Book, Code128/QR Multi-Format Labels, Bulk CSV/Excel Booking,
Warehouse Racks & Non-Destructive Reconciliation, NDR & Rescheduling, Reverse Logistics Returns,
Lost/Damaged Incidents & Claims, Weight Discrepancies, Support Tickets & Customer Feedback,
SLA Policies & Breaches, Workforce Leave/Shift & Vehicle Maintenance Guards, Offline Sync,
Excel Analytics Exports, and Control Tower Summary inside the Virudhunagar Prototype.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import zipfile

import pytest

from app.core.security import create_access_token
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.dispatch_network import DeliveryAttempt
from app.models.enums import ParcelStatus, PaymentStatus, ScanType, ServiceType, UserRole, VehicleStatus
from app.models.finance import Payment
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.region import RegionActivationPolicy
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder
from app.utils.xlsx_helper import write_xlsx_bytes


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


@pytest.fixture
def vnr_env(db_session):
    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=30,
        customer_count=15,
        train_ml=False,
    )
    yield summary
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def test_address_book_bulk_booking_and_multiformat_labels(client, db_session, vnr_env):
    """Covers Customer Address Book CRUD, Bulk CSV/XLSX Preview & Commit, and A4/Thermal Code128+QR PDFs."""
    cust = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    headers = _auth(cust)

    # 1. Address Book CRUD
    r_add = client.post(
        "/api/v1/customers/me/addresses",
        headers=headers,
        json={
            "label": "Sivakasi Press Unit",
            "contact_name": "Murugan Traders",
            "contact_phone": "+91-9842100999",
            "address_line": "42 Bypass Road, Sivakasi",
            "city": "Sivakasi",
            "district": "Virudhunagar",
            "state": "Tamil Nadu",
            "pincode": "626123",
            "is_default_pickup": True,
            "is_default_delivery": False,
        },
    )
    assert r_add.status_code == 201
    addr_id = r_add.json()["id"]
    r_list = client.get("/api/v1/customers/me/addresses", headers=headers)
    assert r_list.status_code == 200
    assert any(a["id"] == addr_id and a["label"] == "Sivakasi Press Unit" for a in r_list.json())

    # 2. Download CSV & XLSX Bulk Templates
    tpl_csv = client.get("/api/v1/parcels/bulk/template?format=csv", headers=headers)
    assert tpl_csv.status_code == 200
    assert b"origin_branch_code" in tpl_csv.content

    tpl_xlsx = client.get("/api/v1/parcels/bulk/template?format=xlsx", headers=headers)
    assert tpl_xlsx.status_code == 200
    assert tpl_xlsx.content[:2] == b"PK"

    # 3. Preview + Commit mixed valid & invalid rows (valid row succeeds even if row 2 fails!)
    xlsx_bytes = write_xlsx_bytes(
        [
            "external_ref",
            "origin_branch_code",
            "dest_branch_code",
            "sender_name",
            "sender_phone",
            "sender_address",
            "sender_city",
            "sender_state",
            "sender_pincode",
            "receiver_name",
            "receiver_phone",
            "receiver_address",
            "receiver_city",
            "receiver_state",
            "receiver_pincode",
            "weight_kg",
            "length_cm",
            "width_cm",
            "height_cm",
            "service_type",
            "parcel_category",
            "payment_method",
            "cod_amount",
            "is_fragile",
            "special_instructions",
        ],
        [
            [
                "REF-OK-1",
                "EXP-SVK-BR01",
                "EXP-APK-BR01",
                "Sender VNR",
                "+91-9842100100",
                "10 Bazaar Road, Sivakasi",
                "Sivakasi",
                "Tamil Nadu",
                "626123",
                "Receiver APK",
                "+91-9842100200",
                "20 Main Road, Aruppukkottai",
                "Aruppukkottai",
                "Tamil Nadu",
                "626101",
                3.2,
                25,
                20,
                15,
                "EXPRESS",
                "PRINTING",
                "ONLINE",
                0,
                "true",
                "Keep upright",
            ],
            [
                "REF-BAD-2",
                "UNKNOWN-BRANCH",
                "EXP-APK-BR01",
                "Bad Sender",
                "+91-9842100100",
                "10 Road",
                "Sivakasi",
                "Tamil Nadu",
                "626123",
                "Bad Recv",
                "+91-9842100200",
                "20 Road",
                "Aruppukkottai",
                "Tamil Nadu",
                "626101",
                2.0,
                20,
                15,
                10,
                "STANDARD",
                "GENERAL",
                "ONLINE",
                0,
                "false",
                "",
            ],
        ],
    )
    prev = client.post(
        "/api/v1/parcels/bulk/preview",
        headers=headers,
        files={"file": ("batch.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev.status_code == 200
    prev_json = prev.json()
    assert prev_json["total_rows"] == 2
    assert prev_json["valid_rows"] == 1
    assert prev_json["invalid_rows"] == 1

    comm = client.post(f"/api/v1/parcels/bulk/{prev_json['job_code']}/commit", headers=headers)
    assert comm.status_code == 200
    comm_json = comm.json()
    assert comm_json["created_count"] == 1
    assert comm_json["failed_count"] == 1
    booked_tn = next(r["tracking_number"] for r in comm_json["rows"] if r["status"] == "BOOKED")

    # 4. Multi-format A4 & Thermal 4x6 Labels + Bulk Label PDF
    for fmt in ("a4", "thermal"):
        lbl = client.get(f"/api/v1/parcels/{booked_tn}/label?format={fmt}", headers=headers)
        assert lbl.status_code == 200
        assert lbl.content[:4] == b"%PDF"

    bulk_lbl = client.get(f"/api/v1/parcels/bulk/jobs/{prev_json['job_code']}/labels?format=thermal", headers=headers)
    assert bulk_lbl.status_code == 200
    assert bulk_lbl.content[:4] == b"%PDF"

    # Cleanup address
    r_del = client.delete(f"/api/v1/customers/me/addresses/{addr_id}", headers=headers)
    assert r_del.status_code == 200


def test_warehouse_ndr_reschedule_returns_incidents_and_weight_discrepancies(client, db_session, vnr_env):
    """Covers Warehouse Reconciliation (non-destructive), NDR Max Attempts, Post-Delivery Returns preserving POD, Incidents+Claims, and Weight Discrepancies."""
    bm = db_session.query(User).filter(User.email == "lf-exp.bm2@vnr-demo.logiflows.example").first()
    cust = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    bm_h = _auth(bm)
    cust_h = _auth(cust)

    # 1. Warehouse locations, dashboard & physical reconciliation (must not mutate CustodyScan)
    wh_dash = client.get(f"/api/v1/warehouse/dashboard?branch_id={svk.id}", headers=bm_h)
    assert wh_dash.status_code == 200
    assert "ageing_buckets" in wh_dash.json()

    scan_before = db_session.query(CustodyScan).count()
    wh_rec = client.post(
        "/api/v1/warehouse/reconcile",
        headers=bm_h,
        json={"branch_id": svk.id, "scanned_tracking_numbers": ["LF-VNR-UNEXPECTED-99"], "notes": "Cycle count"},
    )
    assert wh_rec.status_code == 201
    assert wh_rec.json()["status"] in {"COMPLETED", "DISCREPANCY_FOUND"}
    assert db_session.query(CustodyScan).count() == scan_before  # Custody history untouched

    # 2. NDR queue + 3-attempt RTO enforcement & Reschedule
    parcel = (
        db_session.query(Parcel)
        .filter(Parcel.booking_organization_id == org.id, Parcel.delivery_status == ParcelStatus.DELIVERED)
        .first()
    )
    assert parcel is not None
    # Create an isolated failed parcel in same org for NDR test
    failed_p = Parcel(
        tracking_number="LF-NDR-TEST-001",
        customer_id=cust.id,
        origin_branch_id=svk.id,
        dest_branch_id=svk.id,
        booking_organization_id=org.id,
        current_owner_organization_id=org.id,
        sender_name="Sender",
        sender_phone="+91-9000010001",
        sender_address="10 Road, Sivakasi",
        sender_city="Sivakasi",
        sender_state="Tamil Nadu",
        sender_pincode="626123",
        receiver_name="Recv",
        receiver_phone="+91-9000010002",
        receiver_address="20 Road, Sivakasi",
        receiver_city="Sivakasi",
        receiver_state="Tamil Nadu",
        receiver_pincode="626123",
        weight_kg=2.0,
        length_cm=20.0,
        width_cm=15.0,
        height_cm=10.0,
        volumetric_weight_kg=0.6,
        service_type=ServiceType.STANDARD,
        base_charge=45.0,
        weight_charge=36.0,
        service_charge=0.0,
        tax_amount=14.58,
        total_charge=95.58,
        payment_status=PaymentStatus.PAID,
        delivery_status=ParcelStatus.DELIVERY_FAILED,
        booking_date=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db_session.add(failed_p)
    db_session.flush()
    for att_no in range(1, 4):
        db_session.add(
            DeliveryAttempt(
                organization_id=org.id,
                parcel_id=failed_p.id,
                attempt_number=att_no,
                status="FAILED",
                failure_reason="RECEIVER_UNAVAILABLE",
            )
        )
    db_session.commit()

    # Blocked reattempt after 3 failures
    blocked_re = client.post(
        f"/api/v1/ndr/parcels/{failed_p.tracking_number}/action",
        headers=bm_h,
        json={"action": "SCHEDULE_REATTEMPT"},
    )
    assert blocked_re.status_code == 409

    # Customer reschedule request & manager approval
    resched = client.post(
        "/api/v1/reschedule",
        headers=cust_h,
        json={
            "tracking_number": failed_p.tracking_number,
            "request_type": "DELIVERY",
            "requested_date": (date.today() + timedelta(days=1)).isoformat(),
            "time_window": "EVENING_16_20",
            "reason": "Available after 4 PM",
            "updated_address": "44 New Car Street, Sivakasi",
        },
    )
    assert resched.status_code == 201
    dup_resched = client.post(
        "/api/v1/reschedule",
        headers=cust_h,
        json={
            "tracking_number": failed_p.tracking_number,
            "request_type": "DELIVERY",
            "requested_date": (date.today() + timedelta(days=2)).isoformat(),
            "time_window": "MORNING_09_12",
            "reason": "Duplicate test",
        },
    )
    assert dup_resched.status_code == 409
    rev_res = client.post(
        f"/api/v1/reschedule/{resched.json()['id']}/review",
        headers=bm_h,
        json={"decision": "APPROVE", "review_notes": "Address updated cleanly"},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["status"] == "APPLIED"

    # 3. Customer Post-Delivery Return Request (must preserve existing ProofOfDelivery!)
    deliv_owner = db_session.query(User).filter(User.id == parcel.customer_id).first()
    pod_before = db_session.query(ProofOfDelivery).filter(ProofOfDelivery.parcel_id == parcel.id).first()
    ret_create = client.post(
        "/api/v1/returns",
        headers=_auth(deliv_owner),
        json={"tracking_number": parcel.tracking_number, "return_type": "CUSTOMER_RETURN", "reason_code": "DAMAGED_ITEM", "reason_notes": "Seal torn on box"},
    )
    assert ret_create.status_code == 201
    ret_code = ret_create.json()["return_code"]
    assert client.post(f"/api/v1/returns/{ret_code}/action", headers=bm_h, json={"action": "APPROVE"}).status_code == 200
    ret_done = client.post(
        f"/api/v1/returns/{ret_code}/action",
        headers=bm_h,
        json={"action": "COMPLETE_HANDOVER", "issue_refund": False, "notes": "Returned safely to origin"},
    )
    assert ret_done.status_code == 200
    assert ret_done.json()["status"] == "COMPLETED"
    db_session.refresh(parcel)
    assert parcel.delivery_status == ParcelStatus.DELIVERED  # Original completed delivery preserved!
    if pod_before:
        assert db_session.query(ProofOfDelivery).filter(ProofOfDelivery.id == pod_before.id).first() is not None

    # 4. Incident + Liability Approval Check + Claim Adjudication
    inc_res = client.post(
        "/api/v1/incidents",
        headers=bm_h,
        json={"tracking_number": failed_p.tracking_number, "category": "DAMAGED_PARCEL", "severity": "HIGH", "description": "Outer parcel corner wet during rain transit"},
    )
    assert inc_res.status_code == 201
    inc_code = inc_res.json()["incident_code"]
    unapproved_liab = client.post(
        f"/api/v1/incidents/{inc_code}/investigate",
        headers=bm_h,
        json={"liability_party": "LINEHAUL", "approve_liability": False},
    )
    assert unapproved_liab.status_code == 422
    assert (
        client.post(
            f"/api/v1/incidents/{inc_code}/investigate",
            headers=bm_h,
            json={"status": "RESOLVED", "liability_party": "OPERATIONAL_WEATHER", "approve_liability": True, "resolution_summary": "Verified storm transit"},
        ).status_code
        == 200
    )
    clm = client.post(
        f"/api/v1/incidents/{inc_code}/claims",
        headers=cust_h,
        json={"claimed_amount_inr": 250.0, "justification": "Partial packaging damage"},
    )
    assert clm.status_code == 201
    adj = client.post(
        f"/api/v1/incidents/claims/{clm.json()['claim_code']}/adjudicate",
        headers=bm_h,
        json={"decision": "APPROVE", "approved_amount_inr": 150.0, "review_notes": "Approved partial credit"},
    )
    assert adj.status_code == 200
    assert adj.json()["approved_amount_inr"] == 150.0

    # 5. Weight Discrepancy
    wd = client.post(
        "/api/v1/weight-discrepancies",
        headers=bm_h,
        json={"tracking_number": failed_p.tracking_number, "measured_weight_kg": 4.2, "evidence_notes": "Digital scale check"},
    )
    assert wd.status_code == 201
    assert wd.json()["additional_charge_inr"] > 0
    assert client.post(f"/api/v1/weight-discrepancies/{wd.json()['id']}/dispute", headers=cust_h, json={"reason": "Scale calibration check"}).status_code == 200
    assert client.post(f"/api/v1/weight-discrepancies/{wd.json()['id']}/review", headers=bm_h, json={"decision": "APPROVE"}).json()["status"] == "APPROVED"


def test_support_sla_workforce_leave_maintenance_offline_excel_and_control_tower(client, db_session, vnr_env):
    """Covers Support Tickets (internal note isolation), Customer Feedback, SLA Evaluation,
    Workforce Leave blocking Assignment, Vehicle Maintenance & Breakdown Replacement,
    Idempotent Offline Sync, Excel BI Export (.xlsx), and Unified Control Tower Summary.
    """
    bm = db_session.query(User).filter(User.email == "lf-exp.bm2@vnr-demo.logiflows.example").first()
    admin = db_session.query(User).filter(User.email == "lf-exp.admin@vnr-demo.logiflows.example").first()
    cust = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    agent = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT).first()
    veh1 = db_session.query(Vehicle).filter(Vehicle.organization_id == org.id, Vehicle.status == VehicleStatus.AVAILABLE).first()
    veh2 = db_session.query(Vehicle).filter(Vehicle.organization_id == org.id, Vehicle.status == VehicleStatus.AVAILABLE, Vehicle.id != veh1.id).first()

    bm_h = _auth(bm)
    admin_h = _auth(admin)
    cust_h = _auth(cust)
    agent_h = _auth(agent)

    # 1. Support Ticket + Internal note hidden from customer
    tkt = client.post(
        "/api/v1/support/tickets",
        headers=cust_h,
        json={"organization_id": org.id, "category": "DELAYED_DELIVERY", "priority": "HIGH", "subject": "Where is my parcel?", "description": "Parcel waiting since morning"},
    )
    assert tkt.status_code == 201
    tcode = tkt.json()["ticket_code"]
    assert client.post(f"/api/v1/support/tickets/{tcode}/messages", headers=bm_h, json={"message_body": "Internal escalations note", "is_internal_note": True}).status_code == 200
    assert client.post(f"/api/v1/support/tickets/{tcode}/messages", headers=bm_h, json={"message_body": "Agent dispatched now", "is_internal_note": False}).status_code == 200
    cust_view = client.get(f"/api/v1/support/tickets/{tcode}", headers=cust_h).json()
    assert all(not m["is_internal_note"] for m in cust_view["messages"])

    # 2. Customer Feedback post-delivery (and duplicate prevention)
    deliv_p = db_session.query(Parcel).filter(Parcel.booking_organization_id == org.id, Parcel.delivery_status == ParcelStatus.DELIVERED).first()
    deliv_cust = db_session.query(User).filter(User.id == deliv_p.customer_id).first()
    fb = client.post(
        "/api/v1/feedback",
        headers=_auth(deliv_cust),
        json={"tracking_number": deliv_p.tracking_number, "delivery_rating": 5, "service_rating": 4, "comments": "Smooth Virudhunagar delivery"},
    )
    assert fb.status_code == 201
    assert client.post(
        "/api/v1/feedback",
        headers=_auth(deliv_cust),
        json={"tracking_number": deliv_p.tracking_number, "delivery_rating": 5, "service_rating": 5},
    ).status_code == 409

    # 3. SLA Evaluate & Performance
    assert client.post("/api/v1/sla/evaluate", headers=bm_h).status_code == 200
    perf = client.get("/api/v1/sla/performance", headers=bm_h)
    assert perf.status_code == 200
    assert perf.json()["total_shipments"] >= 1

    # 4. Workforce Approved Leave MUST block assignment
    leave_req = client.post(
        "/api/v1/workforce/leaves",
        headers=agent_h,
        json={
            "leave_type": "SICK",
            "start_date": date.today().isoformat(),
            "end_date": (date.today() + timedelta(days=1)).isoformat(),
            "reason": "Fever rest",
        },
    )
    assert leave_req.status_code == 201
    assert client.post(f"/api/v1/workforce/leaves/{leave_req.json()['id']}/review", headers=bm_h, json={"decision": "APPROVE"}).status_code == 200

    booked_p = db_session.query(Parcel).filter(Parcel.booking_organization_id == org.id, Parcel.origin_branch_id == svk.id, Parcel.delivery_status == ParcelStatus.BOOKED).first()
    if booked_p:
        asgn_fail = client.post(
            "/api/v1/assignments",
            headers=bm_h,
            json={"parcel_id": booked_p.id, "employee_id": agent.id, "assignment_type": "PICKUP"},
        )
        assert asgn_fail.status_code == 409

    # 5. Vehicle Maintenance & Breakdown Replacement
    maint = client.post(
        "/api/v1/fleet/maintenance",
        headers=bm_h,
        json={
            "vehicle_id": veh1.id,
            "maintenance_type": "BRAKE_INSPECTION",
            "scheduled_date": date.today().isoformat(),
            "status": "IN_PROGRESS",
            "notes": "Brake pad change",
        },
    )
    assert maint.status_code == 201
    db_session.refresh(veh1)
    assert veh1.status == VehicleStatus.MAINTENANCE

    brk = client.post(
        "/api/v1/fleet/breakdowns",
        headers=agent_h,
        json={"vehicle_id": veh1.id, "description": "Flat rear tyre near Virudhunagar ring road", "location_text": "NH-44 Bypass"},
    )
    assert brk.status_code == 201
    repl = client.post(
        f"/api/v1/fleet/breakdowns/{brk.json()['id']}/replace-vehicle",
        headers=bm_h,
        json={"replacement_vehicle_id": veh2.id},
    )
    assert repl.status_code == 200
    assert repl.json()["replacement_vehicle_id"] == veh2.id

    # 6. Offline Agent Sync Batch + Duplicate Idempotency
    sync_payload = {
        "events": [
            {"client_event_id": "cli-1", "idempotency_key": "idem-off-1", "event_type": "GPS_PING", "payload": {"lat": 9.45, "lng": 77.80}},
            {"client_event_id": "cli-2", "idempotency_key": "idem-off-2", "event_type": "PICKUP_ARRIVAL", "parcel_id": deliv_p.id, "payload": {}},
        ]
    }
    s1 = client.post("/api/v1/agent-ops/offline-sync", headers=agent_h, json=sync_payload)
    assert s1.status_code == 200
    assert s1.json()["synced"] == 1
    assert s1.json()["conflicts"] == 1  # Already delivered parcel triggers CONFLICT!
    s2 = client.post("/api/v1/agent-ops/offline-sync", headers=agent_h, json=sync_payload)
    assert s2.status_code == 200
    assert s2.json()["duplicates_ignored"] == 2

    # 7. Excel (.xlsx) Analytics Export
    exp = client.post(
        "/api/v1/analytics/exports",
        headers=admin_h,
        json={"report_type": "OVERVIEW", "export_format": "EXCEL", "preset": "last_30d"},
    )
    assert exp.status_code == 201
    dl = client.get(f"/api/v1/analytics/exports/{exp.json()['export_id']}", headers=admin_h)
    assert dl.status_code == 200
    assert dl.content[:2] == b"PK"

    # 8. Control Tower Summary & Enriched Consignment Intelligence Extensions
    ct = client.get("/api/v1/control-tower/summary", headers=admin_h)
    assert ct.status_code == 200
    assert ct.json()["shipments"]["total"] >= 1
    intel = client.get(f"/api/v1/parcels/{deliv_p.tracking_number}/intelligence", headers=admin_h)
    assert intel.status_code == 200
    assert "phase20_extensions" in intel.json()

    # Restore mutated shared-DB employee leave and vehicle status so subsequent session tests remain isolated
    from app.models.operations_extended import EmployeeLeaveRequest, VehicleMaintenanceRecord

    db_session.expire_all()
    db_session.query(EmployeeLeaveRequest).filter(
        EmployeeLeaveRequest.employee_id == agent.id,
        EmployeeLeaveRequest.status == "APPROVED",
    ).update({"status": "CANCELLED"}, synchronize_session=False)
    agent.availability_status = "AVAILABLE"
    db_session.query(VehicleMaintenanceRecord).filter(
        VehicleMaintenanceRecord.vehicle_id == veh1.id,
        VehicleMaintenanceRecord.status == "IN_PROGRESS",
    ).update({"status": "COMPLETED"}, synchronize_session=False)
    veh1.status = VehicleStatus.AVAILABLE
    veh2.status = VehicleStatus.AVAILABLE
    db_session.commit()
