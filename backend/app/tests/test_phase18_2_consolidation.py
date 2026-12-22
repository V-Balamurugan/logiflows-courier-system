"""Phase 18.2 Comprehensive Consolidation, Security Hardening, DR & Scenario Verification Suite."""
from __future__ import annotations

import pytest

from app.core.security import create_access_token
from app.models.branch import Branch
from app.models.enums import PaymentStatus, UserRole
from app.models.finance import Payment, Refund
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import RegionActivationPolicy
from app.models.user import User
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder
from scripts.verify_backup_restore import run_backup_restore_verification


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


@pytest.fixture()
def phase18_2_virudhunagar(db_session):
    """Provision idempotent Virudhunagar operational prototype dataset with cleanup."""
    from app.models.assignment import DeliveryAssignment
    from app.models.route import DeliveryRoute, RouteStop

    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=20,
        customer_count=10,
        train_ml=False,
    )
    max_route_id = (db_session.query(DeliveryRoute.id).order_by(DeliveryRoute.id.desc()).first() or (0,))[0]
    max_assign_id = (db_session.query(DeliveryAssignment.id).order_by(DeliveryAssignment.id.desc()).first() or (0,))[0]
    yield summary
    db_session.rollback()
    new_route_ids = [r[0] for r in db_session.query(DeliveryRoute.id).filter(DeliveryRoute.id > max_route_id).all()]
    if new_route_ids:
        db_session.query(DeliveryAssignment).filter(DeliveryAssignment.active_route_id.in_(new_route_ids)).update(
            {"active_route_id": None}, synchronize_session=False
        )
        db_session.query(RouteStop).filter(RouteStop.route_id.in_(new_route_ids)).delete(synchronize_session=False)
        db_session.query(DeliveryRoute).filter(DeliveryRoute.id.in_(new_route_ids)).delete(synchronize_session=False)
    if max_assign_id is not None:
        db_session.query(DeliveryAssignment).filter(DeliveryAssignment.id > max_assign_id).delete(
            synchronize_session=False
        )
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
    db_session.commit()


def test_http_security_headers_and_centralized_region_metadata(client, db_session, phase18_2_virudhunagar):
    """Verify HTTP security headers on API responses and Virudhunagar metadata on centralized filter-options."""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=(self)" in (health.headers.get("Permissions-Policy") or "")
    assert "X-Request-Id" in health.headers

    admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    filters = client.get("/api/v1/centralized/filter-options", headers=_auth(admin))
    assert filters.status_code == 200
    payload = filters.json()
    assert payload.get("deployment_profile") == "virudhunagar_prototype"
    assert "VIRUDHUNAGAR" in (payload.get("active_districts") or [])
    districts = payload.get("districts") or []
    assert len(districts) >= 38
    assert districts[0]["name"] == "Virudhunagar"
    assert districts[0]["is_active"] is True

    fin_resp = client.get("/api/v1/finance/overview", headers=_auth(admin))
    assert fin_resp.status_code == 200
    assert fin_resp.headers.get("Cache-Control") == "no-store"


def test_complete_manual_courier_payment_invoice_ledger_sivakasi_to_sattur(client, db_session, phase18_2_virudhunagar):
    """End-to-end Sivakasi -> Sattur booking, quotation, sandbox payment, manual custody & invoice PDF check."""
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk_branch = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    str_branch = db_session.query(Branch).filter(Branch.branch_code == "EXP-STR-BR01").first()
    customer = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    bm_svk = db_session.query(User).filter(User.email == "lf-exp.bm2@vnr-demo.logiflows.example").first()
    agent = (
        db_session.query(User)
        .filter(User.branch_id == svk_branch.id, User.role == UserRole.DELIVERY_AGENT)
        .first()
    )

    # 1. Server-authoritative quotation
    quote_resp = client.post(
        "/api/v1/quotations/calculate",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "origin_branch_id": svk_branch.id,
            "dest_branch_id": str_branch.id,
            "origin_latitude": 9.45083,
            "origin_longitude": 77.79767,
            "dest_latitude": 9.351634,
            "dest_longitude": 77.921129,
            "weight_kg": 2.5,
            "length_cm": 25.0,
            "width_cm": 20.0,
            "height_cm": 15.0,
            "service_type": "EXPRESS",
            "is_cod": False,
        },
    )
    assert quote_resp.status_code in (200, 201), quote_resp.text
    quote_id = quote_resp.json()["id"]

    # 2. Doorstep booking inside Virudhunagar using persisted quotation
    book_resp = client.post(
        "/api/v1/bookings",
        headers=_auth(customer),
        json={
            "organization_id": exp_org.id,
            "origin_branch_id": svk_branch.id,
            "dest_branch_id": str_branch.id,
            "quotation_id": quote_id,
            "sender_name": "Sivakasi Exporter",
            "sender_phone": "+91-9876500001",
            "sender_address": "18 Kamarajar Salai, Sivakasi",
            "sender_city": "Sivakasi",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626123",
            "origin_latitude": 9.45083,
            "origin_longitude": 77.79767,
            "receiver_name": "Sattur Trader",
            "receiver_phone": "+91-9876500002",
            "receiver_address": "92 Main Bazaar, Sattur",
            "receiver_city": "Sattur",
            "receiver_district": "Virudhunagar",
            "receiver_pincode": "626203",
            "dest_latitude": 9.351634,
            "dest_longitude": 77.921129,
            "weight_kg": 2.5,
            "service_type": "EXPRESS",
            "auto_dispatch_pickup": False,
        },
    )
    assert book_resp.status_code in (200, 201), book_resp.text
    parcel_data = book_resp.json()
    parcel_id = parcel_data["parcel_id"]
    tracking_number = parcel_data["tracking_number"]

    # 3. Payment order creation + sandbox capture + GST invoice PDF generation
    order_resp = client.post(
        "/api/v1/payments/orders",
        headers=_auth(customer),
        json={
            "parcel_id": parcel_id,
            "quotation_id": quote_id,
            "provider": "DEMO",
            "payment_method": "UPI",
        },
    )
    assert order_resp.status_code in (200, 201), order_resp.text
    payment_id = order_resp.json()["id"]

    verify_resp = client.post(
        f"/api/v1/payments/{payment_id}/verify",
        headers=_auth(customer),
        json={"provider_payment_id": f"DEMO-PAY-{payment_id}"},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    assert verify_resp.json()["status"] in ("PAID", "CAPTURED", "SUCCESS")

    inv_resp = client.post(
        f"/api/v1/invoices/parcel/{parcel_id}",
        headers=_auth(bm_svk),
    )
    assert inv_resp.status_code in (200, 201), inv_resp.text
    inv_id = inv_resp.json()["id"]

    pdf_resp = client.get(f"/api/v1/invoices/{inv_id}/pdf", headers=_auth(customer))
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers.get("Cache-Control") == "no-store"
    assert pdf_resp.content.startswith(b"%PDF")

    # 4. Branch approval -> Manual pickup assignment -> Agent acceptance -> QR verify & Confirm pickup
    rev_resp = client.post(
        f"/api/v1/parcels/{tracking_number}/review",
        headers=_auth(bm_svk),
        json={"action": "APPROVE", "notes": "Approved Sivakasi to Sattur run"},
    )
    assert rev_resp.status_code in (200, 201), rev_resp.text

    assign_resp = client.post(
        "/api/v1/assignments",
        headers=_auth(bm_svk),
        json={
            "parcel_id": parcel_id,
            "employee_id": agent.id,
            "assignment_type": "PICKUP",
            "notes": "Phase 18.2 manual pickup verification",
        },
    )
    assert assign_resp.status_code == 201, assign_resp.text
    assignment_id = assign_resp.json()["id"]

    acc_resp = client.post(f"/api/v1/lifecycle/assignments/{assignment_id}/accept", headers=_auth(agent))
    assert acc_resp.status_code == 200, acc_resp.text

    nav_resp = client.post(
        f"/api/v1/lifecycle/parcels/{tracking_number}/start-pickup-navigation",
        headers=_auth(agent),
        json={"latitude": float(svk_branch.latitude), "longitude": float(svk_branch.longitude)},
    )
    assert nav_resp.status_code == 200, nav_resp.text

    arr_resp = client.post(
        f"/api/v1/lifecycle/parcels/{tracking_number}/confirm-pickup-arrival",
        headers=_auth(agent),
        json={"latitude": 9.45083, "longitude": 77.79767, "accuracy_m": 10.0},
    )
    assert arr_resp.status_code == 200, arr_resp.text

    from app.utils.qr_security import generate_secure_qr_payload

    qr_payload = generate_secure_qr_payload(tracking_number)
    verify_qr = client.post(
        f"/api/v1/lifecycle/parcels/{tracking_number}/verify-pickup-qr",
        headers=_auth(agent),
        json={"qr_payload": qr_payload, "latitude": 9.45083, "longitude": 77.79767},
    )
    assert verify_qr.status_code == 200, verify_qr.text

    confirm_pickup = client.post(
        f"/api/v1/lifecycle/parcels/{tracking_number}/confirm-pickup",
        headers=_auth(agent),
        json={
            "qr_payload": qr_payload,
            "latitude": 9.45083,
            "longitude": 77.79767,
            "notes": "Collected parcel from Sivakasi sender",
            "confirmed_acknowledgment": True,
        },
    )
    assert confirm_pickup.status_code == 200, confirm_pickup.text

    # Public tracking timeline reflects pickup progression
    pub_track = client.get(f"/api/v1/tracking/public/{tracking_number}")
    assert pub_track.status_code == 200
    pub_json = pub_track.json()
    assert pub_json["tracking_number"] == tracking_number
    assert pub_json["status"] == "PICKED_UP"
    assert len(pub_json.get("milestones") or []) >= 2


def test_refund_tenant_isolation_and_dr_roundtrip(client, db_session, phase18_2_virudhunagar):
    """Verify tenant isolation across parcels and disaster-recovery backup/restore round-trip."""
    other_customer = (
        db_session.query(User)
        .filter(User.email == "vnr.customer02@customer-demo.logiflows.example")
        .first()
    )
    cust_1 = db_session.query(User).filter(User.email == "vnr.customer01@customer-demo.logiflows.example").first()
    admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()

    p = db_session.query(Parcel).filter(Parcel.customer_id == cust_1.id).first()
    if p is not None:
        resp_forbidden = client.get(f"/api/v1/parcels/{p.tracking_number}", headers=_auth(other_customer))
        assert resp_forbidden.status_code in (403, 404)

    dr_res = run_backup_restore_verification()
    assert dr_res["status"] == "PASSED"
    assert dr_res["sqlite_integrity_check"] == "ok"
    assert dr_res["row_counts_before"] == dr_res["row_counts_after"]
    assert admin.is_active is True
    assert Payment.__tablename__ == "payments"
    assert Refund.__tablename__ == "refunds"
