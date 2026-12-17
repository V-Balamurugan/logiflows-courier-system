"""Phase 18 Comprehensive Financial Management, Pricing, Payments, COD, Ledger & Concurrency Test Suite."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, settings
from app.core.security import create_access_token, get_password_hash
from app.database.session import Base
from app.models.branch import Branch
from app.models.ecosystem import Invoice
from app.models.enums import OperatingStatus, ParcelStatus, PaymentStatus, ServiceType, UserRole
from app.models.finance import (
    CashRemittance,
    CODCollection,
    CompanySettlement,
    CreditNote,
    JournalEntry,
    JournalLine,
    Payment,
    PaymentProviderEvent,
    Quotation,
    ReconciliationRecord,
    Refund,
)
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.reliability import DomainOutboxEvent, PlatformBackgroundJob
from app.models.user import User
from app.services.finance.ledger_service import LedgerService
from app.services.finance.payment_adapters import DemoPaymentProvider
from app.services.platform_worker import PlatformWorker


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _make_finance_session_factory(tmp_path):
    db_url = os.environ.get("DATABASE_URL", "")
    if db_url.startswith("postgresql"):
        eng = create_engine(db_url, pool_pre_ping=True)
        Base.metadata.create_all(bind=eng)
        return sessionmaker(autocommit=False, autoflush=False, bind=eng), eng
    db_path = tmp_path / "phase18_finance.db"
    eng = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    with eng.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.commit()
    Base.metadata.create_all(bind=eng)
    return sessionmaker(autocommit=False, autoflush=False, bind=eng), eng


def _seed_finance_org(db, *, suffix: str = "A"):
    uid = uuid.uuid4().hex[:6].upper()
    org = Organization(
        name=f"TN Express {suffix} {uid}",
        code=f"TNE-{suffix}-{uid}",
        contact_email=f"fin_{suffix.lower()}_{uid.lower()}@logiflows.in",
        is_active=True,
        is_demo=True,
    )
    db.add(org)
    db.flush()

    br_mdu = Branch(
        organization_id=org.id,
        branch_code=f"MDU-{uid}",
        branch_name=f"Madurai Hub {uid}",
        address="10 Anna Salai",
        pincode="625001",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email=f"mdu_{uid.lower()}@logiflows.in",
        contact_phone="9840010001",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
        is_demo=True,
    )
    br_cbe = Branch(
        organization_id=org.id,
        branch_code=f"CBE-{uid}",
        branch_name=f"Coimbatore Hub {uid}",
        address="45 Avinashi Rd",
        pincode="641018",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        country="India",
        contact_email=f"cbe_{uid.lower()}@logiflows.in",
        contact_phone="9840010002",
        latitude=11.0168,
        longitude=76.9558,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
        is_demo=True,
    )
    db.add_all([br_mdu, br_cbe])
    db.flush()

    pw = get_password_hash("Logi@123")
    admin1 = User(
        email=f"admin1_{uid.lower()}@logiflows.in",
        full_name=f"Finance Admin 1 {uid}",
        hashed_password=pw,
        role=UserRole.ORG_ADMIN,
        organization_id=org.id,
        is_active=True,
    )
    admin2 = User(
        email=f"admin2_{uid.lower()}@logiflows.in",
        full_name=f"Finance Admin 2 {uid}",
        hashed_password=pw,
        role=UserRole.ORG_ADMIN,
        organization_id=org.id,
        is_active=True,
    )
    mgr = User(
        email=f"mgr_{uid.lower()}@logiflows.in",
        full_name=f"Branch Manager {uid}",
        hashed_password=pw,
        role=UserRole.BRANCH_MANAGER,
        organization_id=org.id,
        branch_id=br_cbe.id,
        is_active=True,
    )
    agent = User(
        email=f"agent_{uid.lower()}@logiflows.in",
        full_name=f"Courier Agent {uid}",
        hashed_password=pw,
        role=UserRole.DELIVERY_AGENT,
        organization_id=org.id,
        branch_id=br_cbe.id,
        is_active=True,
    )
    cust = User(
        email=f"cust_{uid.lower()}@logiflows.in",
        full_name=f"Customer {uid}",
        hashed_password=pw,
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db.add_all([admin1, admin2, mgr, agent, cust])
    db.commit()
    return {
        "org": org,
        "br_mdu": br_mdu,
        "br_cbe": br_cbe,
        "admin1": admin1,
        "admin2": admin2,
        "mgr": mgr,
        "agent": agent,
        "cust": cust,
    }


@pytest.fixture()
def fin_ctx(tmp_path):
    SessionFactory, eng = _make_finance_session_factory(tmp_path)
    from app.database.session import get_db
    from app.main import app

    def _override_get_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    db = SessionFactory()
    yield SessionFactory, db, TestClient(app)
    db.close()
    app.dependency_overrides.clear()
    eng.dispose()


def _assert_all_journals_balanced(db, org_id: int) -> None:
    entries = db.query(JournalEntry).filter(JournalEntry.organization_id == org_id).all()
    assert len(entries) >= 1
    for je in entries:
        d = sum((Decimal(str(l.amount)) for l in je.lines if l.line_type == "DEBIT"), Decimal("0.00"))
        c = sum((Decimal(str(l.amount)) for l in je.lines if l.line_type == "CREDIT"), Decimal("0.00"))
        assert d == c, f"Unbalanced journal {je.entry_number}: debits={d}, credits={c}"


def test_tariff_versioning_quotation_gst_and_scenario_a_prepaid_flow(fin_ctx):
    """Scenario A: Tariff v1/v2 lock, Tamil Nadu CGST+SGST vs inter-state IGST, prepaid dispatch hold & PDF invoice."""
    _, db, client = fin_ctx
    seed = _seed_finance_org(db, suffix="A")
    org, br_mdu, br_cbe = seed["org"], seed["br_mdu"], seed["br_cbe"]
    admin1, cust = seed["admin1"], seed["cust"]

    # 1. Configure GST tax profile
    t_resp = client.post(
        "/api/v1/tax-configurations",
        headers=_auth(admin1),
        json={
            "gst_registered": True,
            "legal_entity_name": "TN Express Logistics Pvt Ltd",
            "legal_entity_address": "Anna Salai, Madurai, Tamil Nadu",
            "seller_gstin": "33AABCT1234F1Z5",
            "place_of_supply_state": "Tamil Nadu",
            "hsn_sac_code": "996812",
            "cgst_rate_pct": "9.00",
            "sgst_rate_pct": "9.00",
            "igst_rate_pct": "18.00",
        },
    )
    assert t_resp.status_code == 201

    # 2. Publish tariff v1
    r1 = client.post(
        "/api/v1/tariffs",
        headers=_auth(admin1),
        json={
            "code": "EXP-TN",
            "name": "TN Express Tariff",
            "service_type": "EXPRESS",
            "base_charge": "80.00",
            "minimum_charge": "80.00",
            "per_km_rate": "2.00",
            "per_kg_rate": "30.00",
            "express_surcharge": "40.00",
            "estimated_sla_days": 2,
        },
    )
    assert r1.status_code == 201
    assert r1.json()["active_version"]["version_number"] == 1

    # 3. Customer computes persistent intra-state quotation (Madurai -> Coimbatore => CGST + SGST)
    q_resp = client.post(
        "/api/v1/quotations/calculate",
        headers=_auth(cust),
        json={
            "organization_id": org.id,
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "service_type": "EXPRESS",
            "sender_city": "Madurai",
            "sender_district": "Madurai",
            "sender_state": "Tamil Nadu",
            "receiver_city": "Coimbatore",
            "receiver_district": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "weight_kg": 4.0,
            "length_cm": 30,
            "width_cm": 25,
            "height_cm": 20,  # volumetric = 15000/5000 = 3.0 < 4.0 -> chargeable 4.0 kg
            "payment_method_preference": "UPI",
        },
    )
    assert q_resp.status_code == 201
    qt = q_resp.json()
    assert Decimal(str(qt["chargeable_weight_kg"])) == Decimal("4.000")
    assert Decimal(str(qt["cgst_amount"])) > Decimal("0.00")
    assert Decimal(str(qt["sgst_amount"])) > Decimal("0.00")
    assert Decimal(str(qt["igst_amount"])) == Decimal("0.00")
    v1_total = Decimal(str(qt["total_amount"]))

    # Also verify inter-state IGST calculation
    q_igst = client.post(
        "/api/v1/quotations/calculate",
        headers=_auth(cust),
        json={
            "organization_id": org.id,
            "origin_branch_id": br_mdu.id,
            "service_type": "EXPRESS",
            "sender_state": "Tamil Nadu",
            "receiver_state": "Karnataka",
            "weight_kg": 1.0,
            "length_cm": 50,
            "width_cm": 40,
            "height_cm": 30,  # volumetric = 60000/5000 = 12.0 kg > 1.0 kg!
        },
    )
    assert q_igst.status_code == 201
    assert Decimal(str(q_igst.json()["chargeable_weight_kg"])) == Decimal("12.000")
    assert Decimal(str(q_igst.json()["igst_amount"])) > Decimal("0.00")
    assert Decimal(str(q_igst.json()["cgst_amount"])) == Decimal("0.00")

    # 4. Publish tariff v2 — existing quotation v1 price MUST remain locked!
    r2 = client.post(
        "/api/v1/tariffs",
        headers=_auth(admin1),
        json={
            "code": "EXP-TN",
            "name": "TN Express Tariff v2",
            "service_type": "EXPRESS",
            "base_charge": "250.00",
            "minimum_charge": "250.00",
            "per_km_rate": "5.00",
            "per_kg_rate": "60.00",
        },
    )
    assert r2.status_code == 201
    assert r2.json()["active_version"]["version_number"] == 2

    # 5. Book parcel using v1 quotation -> must hold prepaid online dispatch until paid
    book_resp = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Arun",
            "sender_phone": "9840011122",
            "sender_address": "22 South Veli St",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Meena",
            "receiver_phone": "9840033344",
            "receiver_address": "88 Race Course Rd",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641018",
            "weight_kg": 4.0,
            "length_cm": 30,
            "width_cm": 25,
            "height_cm": 20,
            "service_type": "EXPRESS",
            "quotation_id": qt["id"],
            "payment_method_preference": "UPI",
        },
    )
    assert book_resp.status_code == 201
    parcel_json = book_resp.json()
    assert Decimal(str(parcel_json["total_charge"])).quantize(Decimal("0.01")) == v1_total
    assert parcel_json["dispatch_held_for_payment"] is True
    assert parcel_json["payment_status"] == "PENDING"
    assert parcel_json["delivery_status"] == "BOOKED"

    # Re-using accepted quotation must fail (409)
    dup_use = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Arun",
            "sender_phone": "9840011122",
            "sender_address": "22 South Veli St",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Meena",
            "receiver_phone": "9840033344",
            "receiver_address": "88 Race Course Rd",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641018",
            "weight_kg": 4.0,
            "length_cm": 30,
            "width_cm": 25,
            "height_cm": 20,
            "service_type": "EXPRESS",
            "quotation_id": qt["id"],
        },
    )
    assert dup_use.status_code == 409

    # 6. Create sandbox UPI payment order & verify capture
    pay_ord = client.post(
        "/api/v1/payments/orders",
        headers=_auth(cust),
        json={
            "parcel_id": parcel_json["id"],
            "quotation_id": qt["id"],
            "provider": "DEMO",
            "payment_method": "UPI",
            "idempotency_key": f"ord-{parcel_json['id']}",
        },
    )
    assert pay_ord.status_code == 201
    pay_id = pay_ord.json()["id"]

    # Idempotent order creation returns exact same record
    pay_ord_dup = client.post(
        "/api/v1/payments/orders",
        headers=_auth(cust),
        json={
            "parcel_id": parcel_json["id"],
            "provider": "DEMO",
            "payment_method": "UPI",
            "idempotency_key": f"ord-{parcel_json['id']}",
        },
    )
    assert pay_ord_dup.status_code == 201
    assert pay_ord_dup.json()["id"] == pay_id

    cap_resp = client.post(
        f"/api/v1/payments/{pay_id}/verify",
        headers=_auth(cust),
        json={"simulate_outcome": "CAPTURED"},
    )
    assert cap_resp.status_code == 200
    assert cap_resp.json()["status"] == "CAPTURED"

    # Parcel dispatch hold released, payment PAID, but physical delivery_status stays BOOKED!
    db.expire_all()
    p_db = db.query(Parcel).filter(Parcel.id == parcel_json["id"]).first()
    assert p_db.payment_status == PaymentStatus.PAID
    assert p_db.dispatch_held_for_payment is False
    assert p_db.delivery_status == ParcelStatus.BOOKED

    # 7. Verify generated GST Tax Invoice + downloadable ReportLab PDF
    inv_list = client.get("/api/v1/invoices", headers=_auth(cust))
    assert inv_list.status_code == 200
    assert len(inv_list.json()) >= 1
    inv_id = inv_list.json()[0]["id"]
    assert inv_list.json()[0]["invoice_type"] == "TAX_INVOICE"

    pdf_resp = client.get(f"/api/v1/invoices/{inv_id}/pdf", headers=_auth(cust))
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content[:5] == b"%PDF-"

    _assert_all_journals_balanced(db, org.id)

    # Expired quotation test
    exp_qt = db.query(Quotation).filter(Quotation.id == q_igst.json()["id"]).first()
    exp_qt.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    exp_book = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Arun",
            "sender_phone": "9840011122",
            "sender_address": "22 South Veli St",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Meena",
            "receiver_phone": "9840033344",
            "receiver_address": "88 Race Course Rd",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641018",
            "weight_kg": 1.0,
            "length_cm": 10,
            "width_cm": 10,
            "height_cm": 10,
            "quotation_id": exp_qt.id,
        },
    )
    assert exp_book.status_code == 409


def test_scenario_b_cod_liability_separation_remittance_reconciliation_and_settlement(fin_ctx):
    """Scenario B: Merchant COD INR 1500 + Shipping fee separated, 2-party remittance discrepancy, reconciliation & maker-checker settlement."""
    _, db, client = fin_ctx
    seed = _seed_finance_org(db, suffix="B")
    org, br_mdu, br_cbe = seed["org"], seed["br_mdu"], seed["br_cbe"]
    admin1, admin2, mgr, agent, cust = seed["admin1"], seed["admin2"], seed["mgr"], seed["agent"], seed["cust"]

    # Create COD parcel
    qt = client.post(
        "/api/v1/quotations/calculate",
        headers=_auth(cust),
        json={
            "organization_id": org.id,
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "service_type": "STANDARD",
            "sender_state": "Tamil Nadu",
            "receiver_state": "Tamil Nadu",
            "weight_kg": 2.0,
            "length_cm": 20,
            "width_cm": 15,
            "height_cm": 10,
            "is_cod": True,
            "cod_amount": 1500.0,
            "payment_method_preference": "COD",
        },
    ).json()

    parcel = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Silk Seller",
            "sender_phone": "9840055566",
            "sender_address": "10 Palace Rd",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Buyer",
            "receiver_phone": "9840077788",
            "receiver_address": "44 RS Puram",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641002",
            "weight_kg": 2.0,
            "length_cm": 20,
            "width_cm": 15,
            "height_cm": 10,
            "service_type": "STANDARD",
            "quotation_id": qt["id"],
            "payment_method_preference": "COD",
            "is_cod": True,
            "cod_amount": 1500.0,
        },
    ).json()
    assert parcel["dispatch_held_for_payment"] is False  # COD proceeds in dispatch workflow

    # Agent collects Merchant COD + unpaid shipping fee at delivery
    cod_resp = client.post(
        "/api/v1/cod/collections",
        headers=_auth(agent),
        json={
            "parcel_id": parcel["id"],
            "collected_merchant_cod_amount": 1500.0,
            "collected_shipping_amount": float(parcel["total_charge"]),
            "payment_mode": "CASH",
        },
    )
    assert cod_resp.status_code == 201

    # Verify ledger keeps 2300 MERCHANT_COD_LIABILITIES = 1500.00 separate from 4010 SHIPPING_REVENUE
    balances = {
        b["account_code"]: Decimal(b["balance"])
        for b in LedgerService.get_account_balances(db, org.id)
    }
    assert balances["2300"] == Decimal("1500.00")
    assert balances["4010"] < Decimal(str(parcel["total_charge"]))  # net of GST, never contains 1500 COD!

    # Agent submits remittance, manager detects INR 50 shortage -> creates DISCREPANCY ReconciliationRecord
    cod_id = cod_resp.json()["id"]
    rem_resp = client.post(
        "/api/v1/cod/remittances",
        headers=_auth(agent),
        json={"branch_id": br_cbe.id, "cod_collection_ids": [cod_id]},
    )
    assert rem_resp.status_code == 201
    rem_id = rem_resp.json()["id"]
    decl_total = Decimal(rem_resp.json()["declared_total"])

    # Same agent cannot self-acknowledge
    self_ack = client.post(
        f"/api/v1/cod/remittances/{rem_id}/acknowledge",
        headers=_auth(agent),
        json={"verified_total": float(decl_total)},
    )
    assert self_ack.status_code == 403  # delivery agent not manager

    ack = client.post(
        f"/api/v1/cod/remittances/{rem_id}/acknowledge",
        headers=_auth(mgr),
        json={"verified_total": float(decl_total - Decimal("50.00")), "discrepancy_notes": "Short 50 note"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "DISCREPANCY"
    assert ack.json()["reconciliation_ref"] is not None

    recs = client.get("/api/v1/reconciliation", headers=_auth(mgr)).json()
    assert recs[0]["status"] == "DISCREPANCY"
    res_rec = client.post(
        f"/api/v1/reconciliation/{recs[0]['id']}/resolve",
        headers=_auth(mgr),
        json={"resolved_notes": "Agent deposited remaining 50 INR next morning"},
    )
    assert res_rec.status_code == 200
    assert res_rec.json()["status"] == "RESOLVED"

    # Admin 1 prepares settlement; maker-checker blocks self-approval; Admin 2 approves & marks paid
    stl_resp = client.post(
        "/api/v1/settlements/prepare",
        headers=_auth(admin1),
        json={"organization_id": org.id, "platform_commission_pct": 5, "gateway_fee_pct": 2},
    )
    assert stl_resp.status_code == 201
    stl_id = stl_resp.json()["id"]
    assert Decimal(stl_resp.json()["cod_payable_to_merchants"]) == Decimal("1500.00")

    self_stl = client.post(
        f"/api/v1/settlements/{stl_id}/action",
        headers=_auth(admin1),
        json={"action": "APPROVE"},
    )
    assert self_stl.status_code == 409

    appr_stl = client.post(
        f"/api/v1/settlements/{stl_id}/action",
        headers=_auth(admin2),
        json={"action": "APPROVE"},
    )
    assert appr_stl.status_code == 200
    assert appr_stl.json()["status"] == "APPROVED"

    paid_stl = client.post(
        f"/api/v1/settlements/{stl_id}/action",
        headers=_auth(admin2),
        json={"action": "MARK_PAID", "payout_reference": "UTR-TN-20261210"},
    )
    assert paid_stl.status_code == 200
    assert paid_stl.json()["status"] == "PAID"
    _assert_all_journals_balanced(db, org.id)


def test_scenario_c_cancellation_maker_checker_refund_credit_note_and_reversal(fin_ctx):
    """Scenario C: High-value refund maker-checker, excess-refund block, CreditNote & compensating journal reversal."""
    _, db, client = fin_ctx
    seed = _seed_finance_org(db, suffix="C")
    org, br_mdu, br_cbe = seed["org"], seed["br_mdu"], seed["br_cbe"]
    admin1, admin2, cust = seed["admin1"], seed["admin2"], seed["cust"]

    parcel = client.post(
        "/api/v1/parcels",
        headers=_auth(cust),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Heavy Shipper",
            "sender_phone": "9840088899",
            "sender_address": "1 Main Rd",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Receiver",
            "receiver_phone": "9840099900",
            "receiver_address": "2 Park St",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641018",
            "weight_kg": 45.0,  # > INR 1000 charge -> triggers maker-checker
            "length_cm": 40,
            "width_cm": 30,
            "height_cm": 20,
            "service_type": "EXPRESS",
        },
    ).json()

    ord_resp = client.post(
        "/api/v1/payments/orders",
        headers=_auth(cust),
        json={"parcel_id": parcel["id"], "provider": "DEMO", "payment_method": "CARD"},
    )
    pay_id = ord_resp.json()["id"]
    client.post(f"/api/v1/payments/{pay_id}/verify", headers=_auth(cust), json={"simulate_outcome": "CAPTURED"})

    # Reject excess refund
    excess_resp = client.post(
        "/api/v1/refunds",
        headers=_auth(admin1),
        json={
            "parcel_id": parcel["id"],
            "payment_id": pay_id,
            "requested_amount": float(parcel["total_charge"]) + 500.0,
            "reason": "Too high",
            "trigger_type": "CANCELLATION",
        },
    )
    assert excess_resp.status_code == 409

    # Valid high-value refund requested by admin1 -> self-approve must fail (409)
    rfd_resp = client.post(
        "/api/v1/refunds",
        headers=_auth(admin1),
        json={
            "parcel_id": parcel["id"],
            "payment_id": pay_id,
            "requested_amount": float(parcel["total_charge"]),
            "reason": "Order cancelled before pickup",
            "trigger_type": "CANCELLATION",
        },
    )
    assert rfd_resp.status_code == 201
    rfd_id = rfd_resp.json()["id"]
    assert rfd_resp.json()["requires_maker_checker"] is True

    self_appr = client.post(f"/api/v1/refunds/{rfd_id}/action", headers=_auth(admin1), json={"action": "APPROVE"})
    assert self_appr.status_code == 409

    appr = client.post(f"/api/v1/refunds/{rfd_id}/action", headers=_auth(admin2), json={"action": "APPROVE"})
    assert appr.status_code == 200
    assert appr.json()["status"] == "APPROVED"

    exe = client.post(f"/api/v1/refunds/{rfd_id}/action", headers=_auth(admin2), json={"action": "EXECUTE"})
    assert exe.status_code == 200
    assert exe.json()["status"] == "COMPLETED"
    assert exe.json()["credit_note_id"] is not None

    # Confirm payment refunded & CreditNote persisted & balanced ledger
    pay_after = client.get(f"/api/v1/payments/{pay_id}", headers=_auth(admin1)).json()
    assert pay_after["status"] == "REFUNDED"
    cn = db.query(CreditNote).filter(CreditNote.id == exe.json()["credit_note_id"]).first()
    assert cn is not None and Decimal(str(cn.total_amount)) == Decimal(str(parcel["total_charge"])).quantize(Decimal("0.01"))
    _assert_all_journals_balanced(db, org.id)


def test_scenario_d_concurrent_duplicate_webhooks_and_security_isolation(fin_ctx):
    """Scenario D: Concurrent HMAC webhooks (5 threads), invalid signature rejection, expenses/cost & multi-tenant/prod isolation."""
    SessionFactory, db, client = fin_ctx
    seed_a = _seed_finance_org(db, suffix="D1")
    seed_b = _seed_finance_org(db, suffix="D2")
    org_a, br_mdu, br_cbe = seed_a["org"], seed_a["br_mdu"], seed_a["br_cbe"]
    admin_a, admin_b, cust_a = seed_a["admin1"], seed_b["admin1"], seed_a["cust"]

    parcel = client.post(
        "/api/v1/parcels",
        headers=_auth(cust_a),
        json={
            "origin_branch_id": br_mdu.id,
            "dest_branch_id": br_cbe.id,
            "sender_name": "Webhook Sender",
            "sender_phone": "9840012345",
            "sender_address": "9 West Tower St",
            "sender_city": "Madurai",
            "sender_state": "Tamil Nadu",
            "sender_pincode": "625001",
            "receiver_name": "Webhook Receiver",
            "receiver_phone": "9840054321",
            "receiver_address": "11 Gandhipuram",
            "receiver_city": "Coimbatore",
            "receiver_state": "Tamil Nadu",
            "receiver_pincode": "641012",
            "weight_kg": 3.0,
            "length_cm": 20,
            "width_cm": 20,
            "height_cm": 10,
            "service_type": "STANDARD",
        },
    ).json()

    ord_json = client.post(
        "/api/v1/payments/orders",
        headers=_auth(cust_a),
        json={"parcel_id": parcel["id"], "provider": "DEMO", "payment_method": "UPI"},
    ).json()

    webhook_body = json.dumps(
        {
            "event_id": f"evt_demo_{uuid.uuid4().hex[:10]}",
            "event": "payment.captured",
            "provider_order_id": ord_json["provider_order_id"],
            "provider_payment_id": "demo_pay_conc_001",
        }
    ).encode("utf-8")

    # 1. Invalid HMAC signature rejected
    bad_sig = client.post(
        "/api/v1/payment-webhooks/DEMO",
        content=webhook_body,
        headers={"X-LogiFlows-Signature": "forged-hmac-signature", "Content-Type": "application/json"},
    )
    assert bad_sig.status_code == 401

    # 2. Five concurrent duplicate signed webhooks -> captured exactly once!
    valid_sig = DemoPaymentProvider.sign_sandbox_payload(webhook_body)
    from app.main import app

    def _send_hook(_i):
        c = TestClient(app)
        r = c.post(
            "/api/v1/payment-webhooks/DEMO",
            content=webhook_body,
            headers={"X-LogiFlows-Signature": valid_sig, "Content-Type": "application/json"},
        )
        return r.status_code, r.json().get("processing_status")

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(_send_hook, range(5)))

    assert all(code == 200 for code, _ in results)
    assert db.query(PaymentProviderEvent).filter(PaymentProviderEvent.payment_id == ord_json["id"]).count() == 1
    assert db.query(JournalEntry).filter(JournalEntry.parcel_id == parcel["id"]).count() == 1

    # 3. Cross-organization tenant isolation check (Org B admin cannot read/act on Org A payment)
    cross_get = client.get(f"/api/v1/payments/{ord_json['id']}", headers=_auth(admin_b))
    assert cross_get.status_code == 403

    # 4. Expenses receipt validation + transport cost estimate + SQL analytics overview
    bad_exp = client.post(
        "/api/v1/expenses",
        headers=_auth(admin_a),
        json={
            "category": "FUEL",
            "amount": 500.0,
            "description": "Invalid attachment",
            "receipt_mime_type": "text/x-shellscript",
        },
    )
    assert bad_exp.status_code == 422

    exp_resp = client.post(
        "/api/v1/expenses",
        headers=_auth(admin_a),
        json={
            "category": "FUEL",
            "amount": 500.0,
            "description": "Madurai-Coimbatore diesel receipt",
            "receipt_reference": "RCPT-001",
            "receipt_mime_type": "application/pdf",
        },
    )
    assert exp_resp.status_code == 201
    exp_appr = client.post(f"/api/v1/expenses/{exp_resp.json()['id']}/action", headers=_auth(admin_a), json={"action": "APPROVE"})
    assert exp_appr.status_code == 200

    est = client.get("/api/v1/finance/transport-cost-estimate?distance_km=215&parcel_count=10", headers=_auth(admin_a))
    assert est.status_code == 200
    assert est.json()["is_estimated_cost"] is True

    overview = client.get(f"/api/v1/finance/overview?organization_id={org_a.id}&bypass_cache=true", headers=_auth(admin_a))
    assert overview.status_code == 200
    assert Decimal(overview.json()["approved_expenses_inr"]) == Decimal("500.00")

    # 5. Outbox events emitted & PlatformWorker retention/reminder job runs safely
    evt_types = {e.event_type for e in db.query(DomainOutboxEvent).filter(DomainOutboxEvent.organization_id == org_a.id).all()}
    assert "PAYMENT_CAPTURED" in evt_types
    assert "INVOICE_GENERATED" in evt_types
    assert "EXPENSE_RECORDED" in evt_types

    db.add(PlatformBackgroundJob(job_type="FINANCE_REMINDERS", payload_json="{}"))
    db.commit()
    PlatformWorker.run_once(db, max_jobs=10, include_dispatch=False, include_ml=False)

    # 6. Production environment strictly blocks sandbox payment config & DemoPaymentProvider
    with pytest.raises(ValueError, match="PAYMENT_SANDBOX_ENABLED"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="a" * 40,
            DATABASE_URL="postgresql+psycopg://produser:StrongPass99@pg:5432/logiflows",
            PAYMENT_SANDBOX_ENABLED=True,
            DEMO_FEATURES_ENABLED=False,
            EXPOSE_TEST_OTP=False,
            SIMULATED_GPS_ALLOWED=False,
            ML_SYNTHETIC_TRAINING_ALLOWED=False,
            CORS_ORIGINS=["https://app.logiflows.in"],
        )
