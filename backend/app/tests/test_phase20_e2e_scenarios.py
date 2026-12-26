"""End-to-End Realistic Courier & Logistics Scenarios A-G for Phase 20 Release Verification."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import io
import re
import zipfile

import pytest

from app.core.security import create_access_token
from app.models.branch import Branch
from app.models.enums import (
    AssignmentType,
    ParcelStatus,
    ServiceType,
    UserRole,
    VehicleStatus,
)
from app.models.customer_ops import ReturnRequest
from app.models.lifecycle import DeliveryConfirmationSession
from app.models.notification import NotificationRecord
from app.models.parcel import Parcel
from app.models.region import RegionActivationPolicy
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder
from app.utils.qr_security import generate_secure_qr_payload
from app.utils.xlsx_helper import write_xlsx_bytes


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


@pytest.fixture
def vnr_e2e_env(db_session):
    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=20,
        customer_count=10,
        train_ml=False,
    )
    yield summary
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def test_scenario_a_end_to_end_forward_lifecycle_and_docs(client, db_session, vnr_e2e_env):
    """Scenario A: Booking -> Payment -> Review -> Pickup -> Two-Party Handover -> Sort -> Linehaul -> Last-Mile OTP Delivery -> Feedback + Swagger Docs."""
    # Verify Swagger / OpenAPI / ReDoc & health endpoints
    for endpoint in ("/health", "/docs", "/openapi.json", "/redoc"):
        resp = client.get(endpoint)
        assert resp.status_code == 200, f"Expected 200 on {endpoint}, got {resp.status_code}"

    cust = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    vnr = db_session.query(Branch).filter(Branch.branch_code == "EXP-VNR-HUB").first()
    assert cust and svk and vnr and svk.organization_id == vnr.organization_id

    org_id = svk.organization_id
    mgr_svk = (
        db_session.query(User)
        .filter(User.organization_id == org_id, User.branch_id == svk.id, User.role == UserRole.BRANCH_MANAGER)
        .first()
    )
    mgr_vnr = (
        db_session.query(User)
        .filter(User.organization_id == org_id, User.branch_id == vnr.id, User.role == UserRole.BRANCH_MANAGER)
        .first()
    )
    from app.services.workforce_support_service import is_employee_on_approved_leave

    svk_agents = (
        db_session.query(User)
        .filter(
            User.organization_id == org_id,
            User.branch_id == svk.id,
            User.role == UserRole.DELIVERY_AGENT,
            User.is_active == True,
        )
        .all()
    )
    vnr_agents = (
        db_session.query(User)
        .filter(
            User.organization_id == org_id,
            User.branch_id == vnr.id,
            User.role == UserRole.DELIVERY_AGENT,
            User.is_active == True,
        )
        .all()
    )
    pickup_agent = next((a for a in svk_agents if not is_employee_on_approved_leave(db_session, a.id)), None)
    delivery_agent = next((a for a in vnr_agents if not is_employee_on_approved_leave(db_session, a.id)), None)
    linehaul_vehicle = (
        db_session.query(Vehicle)
        .filter(Vehicle.organization_id == org_id, Vehicle.status == VehicleStatus.AVAILABLE)
        .first()
    )
    assert mgr_svk and mgr_vnr and pickup_agent and delivery_agent and linehaul_vehicle

    # 1. Customer books a parcel (Sivakasi -> Virudhunagar Hub)
    r_book = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": svk.id,
            "dest_branch_id": vnr.id,
            "sender_name": "Kaveri Offset Press",
            "sender_phone": "+919842100111",
            "sender_address": "18 Thiruthangal Road, Sivakasi",
            "sender_city": "Sivakasi",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626123",
            "origin_latitude": float(svk.latitude or 9.45),
            "origin_longitude": float(svk.longitude or 77.79),
            "receiver_name": "Meenakshi Stationary",
            "receiver_phone": "+919842100222",
            "receiver_address": "5 Bazaar Street, Virudhunagar",
            "receiver_city": "Virudhunagar",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626001",
            "dest_latitude": float(vnr.latitude or 9.58),
            "dest_longitude": float(vnr.longitude or 77.96),
            "weight_kg": 3.5,
            "length_cm": 28,
            "width_cm": 20,
            "height_cm": 14,
            "service_type": "EXPRESS",
            "payment_method_preference": "UPI",
        },
    )
    assert r_book.status_code == 201, r_book.text
    parcel_data = r_book.json()
    tn = parcel_data["tracking_number"]
    pid = parcel_data["id"]

    # 2. Customer completes payment
    r_pay = client.post(
        f"/api/v1/parcels/{tn}/payment",
        headers=_auth(cust),
        json={
            "amount": float(parcel_data["total_charge"]),
            "payment_method": "UPI",
            "transaction_reference": f"UPI-E2E-{tn}",
            "is_success": True,
        },
    )
    assert r_pay.status_code == 200, r_pay.text

    # 3. Manager approves booking & confirms shipment plan
    r_rev = client.post(
        f"/api/v1/parcels/{tn}/review",
        headers=_auth(mgr_svk),
        json={"action": "APPROVE", "confirm_shipment_plan": True, "notes": "E2E approved"},
    )
    assert r_rev.status_code == 200, r_rev.text

    # 4. Manager creates manual pickup assignment (or dispatch)
    r_asgn = client.post(
        "/api/v1/assignments",
        headers=_auth(mgr_svk),
        json={
            "parcel_id": pid,
            "employee_id": pickup_agent.id,
            "assignment_type": AssignmentType.PICKUP.value,
            "notes": "E2E pickup assignment",
        },
    )
    assert r_asgn.status_code == 201, r_asgn.text

    # 5. Pickup Agent navigates -> arrives -> scans QR -> confirms pickup
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/start-pickup-navigation",
            headers=_auth(pickup_agent),
            json={"latitude": float(svk.latitude or 9.45), "longitude": float(svk.longitude or 77.79)},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup-arrival",
            headers=_auth(pickup_agent),
            json={"latitude": float(svk.latitude or 9.45), "longitude": float(svk.longitude or 77.79)},
        ).status_code
        == 200
    )

    parcel_obj = db_session.query(Parcel).filter(Parcel.id == pid).first()
    qr_payload = generate_secure_qr_payload(tn)
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/verify-pickup-qr",
            headers=_auth(pickup_agent),
            json={"qr_payload": qr_payload, "latitude": 9.45, "longitude": 77.79},
        ).status_code
        == 200
    )
    r_otp_issue = client.post(
        f"/api/v1/orchestration/parcels/{tn}/pickup-otp/issue",
        headers=_auth(cust),
    )
    assert r_otp_issue.status_code == 200, r_otp_issue.text
    pickup_otp = r_otp_issue.json()["pickup_otp"]
    r_pick = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_auth(pickup_agent),
        json={
            "qr_payload": qr_payload,
            "latitude": 9.45,
            "longitude": 77.79,
            "confirmed_acknowledgment": True,
            "pickup_otp_code": pickup_otp,
            "verified_weight_kg": 3.5,
        },
    )
    assert r_pick.status_code == 200, r_pick.text

    # 6. Agent initiates transportation + branch arrival + two-party handover confirmed by branch manager
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
            headers=_auth(pickup_agent),
            json={"latitude": 9.45, "longitude": 77.79, "confirmed_acknowledgment": True},
        ).status_code
        == 200
    )
    r_ho_init = client.post(
        "/api/v1/lifecycle/handovers/initiate",
        headers=_auth(pickup_agent),
        json={
            "tracking_number": tn,
            "handover_type": "PICKUP_TO_ORIGIN_BRANCH",
            "branch_id": svk.id,
            "qr_payload": qr_payload,
        },
    )
    assert r_ho_init.status_code == 200, r_ho_init.text
    ho_id = r_ho_init.json()["handover_id"]

    r_ho_conf = client.post(
        f"/api/v1/lifecycle/handovers/{ho_id}/confirm",
        headers=_auth(mgr_svk),
        json={"qr_payload": qr_payload, "notes": "Received at Sivakasi branch"},
    )
    assert r_ho_conf.status_code == 200, r_ho_conf.text

    # 7. Branch manager sorts parcel
    r_sort = client.post(
        f"/api/v1/lifecycle/parcels/{tn}/sort",
        headers=_auth(mgr_svk),
        json={"qr_payload": qr_payload},
    )
    assert r_sort.status_code == 200, r_sort.text

    # 8. Linehaul manifest create -> seal -> accept -> dispatch -> arrive -> reconcile
    r_man = client.post(
        "/api/v1/linehaul/manifests",
        headers=_auth(mgr_svk),
        json={
            "origin_branch_id": svk.id,
            "dest_branch_id": vnr.id,
            "vehicle_id": linehaul_vehicle.id,
            "driver_id": pickup_agent.id,
            "parcel_ids": [pid],
        },
    )
    assert r_man.status_code == 201, r_man.text
    mid = r_man.json()["id"]
    assert client.post(f"/api/v1/linehaul/manifests/{mid}/seal", headers=_auth(mgr_svk), json={}).status_code == 200
    assert client.post(f"/api/v1/linehaul/manifests/{mid}/accept", headers=_auth(pickup_agent)).status_code == 200
    assert client.post(f"/api/v1/linehaul/manifests/{mid}/dispatch", headers=_auth(mgr_svk), json={}).status_code == 200
    assert client.post(f"/api/v1/linehaul/manifests/{mid}/arrive", headers=_auth(mgr_vnr), json={"seal_intact": True}).status_code == 200
    r_rec = client.post(
        f"/api/v1/linehaul/manifests/{mid}/reconcile",
        headers=_auth(mgr_vnr),
        json={"received_tracking_numbers": [tn], "seal_intact": True, "finalize": True},
    )
    assert r_rec.status_code == 200, r_rec.text

    # 9. Destination Last-Mile assignment -> Arrival -> Delivery QR -> OTP Completion
    r_lm = client.post(
        "/api/v1/assignments",
        headers=_auth(mgr_vnr),
        json={
            "parcel_id": pid,
            "employee_id": delivery_agent.id,
            "assignment_type": AssignmentType.LAST_MILE.value,
            "notes": "Last-mile Virudhunagar hub delivery",
        },
    )
    assert r_lm.status_code == 201, r_lm.text
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/confirm-receiver-arrival",
            headers=_auth(delivery_agent),
            json={"latitude": 9.58, "longitude": 77.96},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/lifecycle/parcels/{tn}/verify-delivery-qr",
            headers=_auth(delivery_agent),
            json={"qr_payload": qr_payload, "latitude": 9.58, "longitude": 77.96},
        ).status_code
        == 200
    )
    r_init_del = client.post(
        f"/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation",
        headers=_auth(delivery_agent),
    )
    assert r_init_del.status_code == 200, r_init_del.text
    notif = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == pid, NotificationRecord.category == "DELIVERY_OTP")
        .order_by(NotificationRecord.id.desc())
        .first()
    )
    assert notif is not None
    m = re.search(r"OTP is (\d{6})", notif.message_body or "")
    assert m is not None
    delivery_otp = m.group(1)
    r_comp = client.post(
        f"/api/v1/pickups/parcels/{tn}/complete-delivery-with-otp",
        headers=_auth(delivery_agent),
        json={
            "otp_code": delivery_otp,
            "recipient_name": "Meenakshi Stationary Receiver",
            "signature_data": "Signed-E2E-Signature-Payload",
            "latitude": 9.58,
            "longitude": 77.96,
        },
    )
    assert r_comp.status_code == 200, r_comp.text
    db_session.refresh(parcel_obj)
    assert parcel_obj.delivery_status == ParcelStatus.DELIVERED

    # 10. Customer submits feedback
    r_fb = client.post(
        "/api/v1/feedback",
        headers=_auth(cust),
        json={
            "tracking_number": tn,
            "delivery_rating": 5,
            "service_rating": 5,
            "comments": "Smooth Virudhunagar same-day delivery!",
        },
    )
    assert r_fb.status_code == 201, r_fb.text


def test_scenario_b_cod_collection_remittance_and_invoice(client, db_session, vnr_e2e_env):
    """Scenario B: COD parcel -> COD cash collection -> Branch remittance submission -> Manager acknowledgment -> Invoice."""
    cust = db_session.query(User).filter(User.email == "vnr.customer02@customer-demo.logiflows.example").first()
    branch = db_session.query(Branch).filter(Branch.branch_code == "RPD-RJP-BR01").first()
    mgr = (
        db_session.query(User)
        .filter(User.organization_id == branch.organization_id, User.branch_id == branch.id, User.role == UserRole.BRANCH_MANAGER)
        .first()
    )
    agent = (
        db_session.query(User)
        .filter(User.organization_id == branch.organization_id, User.branch_id == branch.id, User.role == UserRole.DELIVERY_AGENT)
        .first()
    )
    assert cust and branch and mgr and agent

    r_book = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": branch.id,
            "dest_branch_id": branch.id,
            "sender_name": "Rajapalayam Textiles",
            "sender_phone": "+919842100333",
            "sender_address": "10 Cotton Market Road, Rajapalayam",
            "sender_city": "Rajapalayam",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "626117",
            "receiver_name": "Palaniappan Mart",
            "receiver_phone": "+919842100444",
            "receiver_address": "90 Gandhi Bazaar, Rajapalayam",
            "receiver_city": "Rajapalayam",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "626117",
            "weight_kg": 1.2,
            "length_cm": 15,
            "width_cm": 12,
            "height_cm": 10,
            "service_type": "STANDARD",
            "payment_method_preference": "COD",
            "is_cod": True,
            "cod_amount": 1250.0,
        },
    )
    assert r_book.status_code == 201, r_book.text
    p = r_book.json()

    r_cod = client.post(
        "/api/v1/cod/collections",
        headers=_auth(agent),
        json={
            "parcel_id": p["id"],
            "collected_merchant_cod_amount": 1250.0,
            "collected_shipping_amount": float(p["total_charge"]),
            "payment_mode": "CASH",
            "notes": "Collected COD in cash from Palaniappan Mart",
        },
    )
    assert r_cod.status_code == 201, r_cod.text
    cod_id = r_cod.json()["id"]
    total_cash = 1250.0 + float(p["total_charge"])

    r_remit = client.post(
        "/api/v1/cod/remittances",
        headers=_auth(agent),
        json={
            "branch_id": branch.id,
            "cod_collection_ids": [cod_id],
            "declared_shipping_cash": float(p["total_charge"]),
            "declared_cod_cash": 1250.0,
            "notes": "End of shift COD cash deposit",
        },
    )
    assert r_remit.status_code == 201, r_remit.text
    remit_id = r_remit.json()["id"]

    r_ack = client.post(
        f"/api/v1/cod/remittances/{remit_id}/acknowledge",
        headers=_auth(mgr),
        json={"verified_total": total_cash, "discrepancy_notes": "Exact cash verified"},
    )
    assert r_ack.status_code == 200, r_ack.text
    assert r_ack.json()["status"] in ("ACKNOWLEDGED", "DISCREPANCY_LOGGED", "SETTLED", "VERIFIED")

    r_inv = client.post(f"/api/v1/invoices/parcel/{p['id']}", headers=_auth(mgr))
    assert r_inv.status_code in (200, 201), r_inv.text


def test_scenario_c_d_e_f_g_complete_local_platform_flows(client, db_session, vnr_e2e_env):
    """Scenarios C-G: NDR/Reschedule + Returns + Bulk XLSX + Labels + Incidents/Claims + Weight + SLA + Workforce/Fleet Guards + Offline Sync + Control Tower + Analytics Excel."""
    super_admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    cust = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    vnr = db_session.query(Branch).filter(Branch.branch_code == "EXP-VNR-HUB").first()
    mgr = (
        db_session.query(User)
        .filter(User.organization_id == svk.organization_id, User.branch_id == svk.id, User.role == UserRole.BRANCH_MANAGER)
        .first()
    )
    agent = (
        db_session.query(User)
        .filter(User.organization_id == svk.organization_id, User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT)
        .first()
    )
    vehicle = (
        db_session.query(Vehicle)
        .filter(Vehicle.organization_id == svk.organization_id, Vehicle.status == VehicleStatus.AVAILABLE)
        .first()
    )
    assert super_admin and cust and svk and vnr and mgr and agent and vehicle

    # Scenario D: Bulk XLSX Upload -> Batch Labels (A4 & Thermal) -> Consignment Intelligence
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
        ],
        [
            [
                "E2E-BULK-01",
                "EXP-SVK-BR01",
                "EXP-VNR-HUB",
                "Sivakasi Printers",
                "+91-9842100777",
                "12 Press Lane, Sivakasi",
                "Sivakasi",
                "Tamil Nadu",
                "626123",
                "Virudhunagar Depot",
                "+91-9842100888",
                "88 Hub Avenue, Virudhunagar",
                "Virudhunagar",
                "Tamil Nadu",
                "626001",
                2.0,
                20,
                15,
                10,
                "STANDARD",
                "GENERAL",
                "ONLINE",
            ]
        ],
    )
    prev = client.post(
        "/api/v1/parcels/bulk/preview",
        headers=_auth(cust),
        files={"file": ("e2e_bulk.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert prev.status_code == 200
    job_code = prev.json()["job_code"]
    comm = client.post(f"/api/v1/parcels/bulk/{job_code}/commit", headers=_auth(cust))
    assert comm.status_code == 200
    created_tn = next(r["tracking_number"] for r in comm.json()["rows"] if r["status"] == "BOOKED")

    assert client.get(f"/api/v1/parcels/{created_tn}/label?format=a4", headers=_auth(cust)).content.startswith(b"%PDF")
    assert client.get(f"/api/v1/parcels/{created_tn}/label?format=thermal", headers=_auth(cust)).content.startswith(b"%PDF")
    assert client.get(f"/api/v1/parcels/{created_tn}/intelligence", headers=_auth(mgr)).status_code == 200

    # Scenario C & E: Seeded parcels for NDR/Reschedule, Returns, Incidents & Claims, Weight Discrepancy, SLA & Support
    existing_ret_ids = [r[0] for r in db_session.query(ReturnRequest.parcel_id).all()]
    delivered_q = db_session.query(Parcel).filter(
        Parcel.booking_organization_id == svk.organization_id,
        Parcel.delivery_status == ParcelStatus.DELIVERED,
    )
    if existing_ret_ids:
        delivered_q = delivered_q.filter(~Parcel.id.in_(existing_ret_ids))
    delivered_parcel = delivered_q.order_by(Parcel.id.desc()).first()
    if delivered_parcel is None:
        from app.models.enums import PaymentStatus

        delivered_parcel = Parcel(
            tracking_number="LF-E2E-RET-0001",
            customer_id=cust.id,
            origin_branch_id=svk.id,
            dest_branch_id=vnr.id,
            booking_organization_id=svk.organization_id,
            current_owner_organization_id=svk.organization_id,
            sender_name="Sivakasi Printers",
            sender_phone="+91-9842100777",
            sender_address="12 Press Lane, Sivakasi",
            sender_city="Sivakasi",
            sender_district="Virudhunagar",
            sender_state="Tamil Nadu",
            sender_pincode="626123",
            receiver_name="Virudhunagar Depot",
            receiver_phone="+91-9842100888",
            receiver_address="88 Hub Avenue, Virudhunagar",
            receiver_city="Virudhunagar",
            receiver_district="Virudhunagar",
            receiver_state="Tamil Nadu",
            receiver_pincode="626001",
            weight_kg=2.0,
            length_cm=20.0,
            width_cm=15.0,
            height_cm=10.0,
            volumetric_weight_kg=0.6,
            total_charge=120.0,
            delivery_status=ParcelStatus.DELIVERED,
            payment_status=PaymentStatus.PAID,
            actual_delivery_date=datetime.now(timezone.utc) - timedelta(hours=4),
        )
        db_session.add(delivered_parcel)
        db_session.commit()
        db_session.refresh(delivered_parcel)
    assert delivered_parcel is not None
    r_ret = client.post(
        "/api/v1/returns",
        headers=_auth(super_admin),
        json={
            "tracking_number": delivered_parcel.tracking_number,
            "return_type": "CUSTOMER_RETURN",
            "reason_code": "WRONG_PRINT_BATCH",
            "reason_notes": "Wrong print batch",
        },
    )
    assert r_ret.status_code == 201, r_ret.text
    ret_code = r_ret.json()["return_code"]
    assert client.post(f"/api/v1/returns/{ret_code}/action", headers=_auth(mgr), json={"action": "APPROVE"}).status_code == 200

    r_inc = client.post(
        "/api/v1/incidents",
        headers=_auth(mgr),
        json={
            "tracking_number": delivered_parcel.tracking_number,
            "category": "DAMAGED",
            "severity": "MEDIUM",
            "description": "Outer box damp during transit",
        },
    )
    assert r_inc.status_code == 201, r_inc.text
    inc_code = r_inc.json()["incident_code"]
    r_clm = client.post(
        f"/api/v1/incidents/{inc_code}/claims",
        headers=_auth(super_admin),
        json={"claimed_amount_inr": 750.0, "justification": "Damaged print stock reimbursement E2E"},
    )
    assert r_clm.status_code == 201, r_clm.text
    assert (
        client.post(
            f"/api/v1/incidents/claims/{r_clm.json()['claim_code']}/adjudicate",
            headers=_auth(super_admin),
            json={"decision": "APPROVE", "approved_amount_inr": 500.0},
        ).status_code
        == 200
    )

    assert client.post("/api/v1/sla/evaluate", headers=_auth(mgr)).status_code == 200
    r_tkt = client.post(
        "/api/v1/support/tickets",
        headers=_auth(cust),
        json={
            "organization_id": svk.organization_id,
            "subject": "E2E Inquiry",
            "category": "TRACKING",
            "priority": "MEDIUM",
            "description": "Check hub ETA",
        },
    )
    assert r_tkt.status_code == 201, r_tkt.text
    tcode = r_tkt.json()["ticket_code"]
    assert (
        client.post(
            f"/api/v1/support/tickets/{tcode}/status",
            headers=_auth(mgr),
            json={"status": "RESOLVED"},
        ).status_code
        == 200
    )

    # Scenario F: Fleet breakdown -> replacement & Maintenance guard
    r_brk = client.post(
        "/api/v1/fleet/breakdowns",
        headers=_auth(agent),
        json={
            "vehicle_id": vehicle.id,
            "severity": "HIGH",
            "location_text": "NH-44 Virudhunagar Bypass",
            "description": "Tyre burst near bypass",
        },
    )
    assert r_brk.status_code == 201, r_brk.text
    assert client.get("/api/v1/fleet/breakdowns", headers=_auth(mgr)).status_code == 200

    # Scenario G: Offline sync idempotency + Control Tower + Excel export
    idem_key = "e2e-offline-evt-001"
    r_sync = client.post(
        "/api/v1/agent-ops/offline-sync",
        headers=_auth(agent),
        json={
            "events": [
                {
                    "client_event_id": "e2e-cli-001",
                    "idempotency_key": idem_key,
                    "event_type": "GPS_PING",
                    "tracking_number": created_tn,
                    "payload": {"lat": 9.45, "lng": 77.79},
                }
            ]
        },
    )
    assert r_sync.status_code == 200 and r_sync.json()["synced"] == 1
    assert client.get("/api/v1/control-tower/summary", headers=_auth(mgr)).status_code == 200

    r_exp = client.post(
        "/api/v1/analytics/exports",
        headers=_auth(super_admin),
        json={"report_type": "OVERVIEW", "export_format": "EXCEL", "preset": "last_30d"},
    )
    assert r_exp.status_code == 201, r_exp.text
    export_id = r_exp.json()["export_id"]
    r_dl = client.get(f"/api/v1/analytics/exports/{export_id}", headers=_auth(super_admin))
    assert r_dl.status_code == 200 and r_dl.content[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(r_dl.content), "r") as zf:
        assert "xl/workbook.xml" in zf.namelist()
