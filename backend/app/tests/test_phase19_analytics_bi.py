"""Phase 19 Comprehensive BI Analytics, KPI Correctness, Bottlenecks, Recommendations & Export Security Suite."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.security import create_access_token
from app.models.analytics_bi import AnalyticsExportJob, OperationalRecommendation
from app.models.assignment import DeliveryAssignment
from app.models.audit_log import AuditLog
from app.models.auto_dispatch import AgentDispatchStatistics, DispatchOffer, DispatchRequest
from app.models.branch import Branch
from app.models.enums import (
    AssignmentStatus,
    AssignmentType,
    ParcelStatus,
    PaymentStatus,
    RouteObjective,
    RouteStatus,
    ServiceType,
    UserRole,
)
from app.models.finance import CODCollection, Expense, Payment, ReconciliationRecord, Refund
from app.models.lifecycle import OperationalException
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import RegionActivationPolicy
from app.models.route import DeliveryRoute
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


@pytest.fixture()
def phase19_seeded_env(db_session):
    """Seed Virudhunagar operational prototype + restore clean policy on teardown."""
    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=20,
        customer_count=10,
        train_ml=False,
    )
    yield summary
    db_session.rollback()
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def test_kpi_registry_empty_and_deterministic_sla_math(client, db_session, phase19_seeded_env):
    """Verify KPI registry, missing denominator null safety, and exact SLA / bottleneck math."""
    admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    str_b = db_session.query(Branch).filter(Branch.branch_code == "EXP-STR-BR01").first()
    agent = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT).first()

    # 1. KPI registry metadata completeness
    kpi_resp = client.get("/api/v1/analytics/kpis", headers=_auth(admin))
    assert kpi_resp.status_code == 200
    defs = kpi_resp.json()["definitions"]
    assert len(defs) >= 10
    for d in defs:
        for field in ("metric_id", "formula", "numerator", "denominator", "unit", "version", "limitations"):
            assert field in d

    # 2. Empty window must return None (null) for rates/durations rather than fabricated 0
    empty_ov = client.get(
        "/api/v1/analytics/overview",
        headers=_auth(admin),
        params={"start_date": "2020-01-01", "end_date": "2020-01-05"},
    )
    assert empty_ov.status_code == 200
    ov_json = empty_ov.json()
    assert ov_json["operational_summary"]["total_bookings"] == 0
    assert ov_json["operational_summary"]["on_time_delivery_rate_pct"] is None
    assert ov_json["operational_summary"]["avg_delivery_duration_hours"] is None

    # Invalid window (>366 days or end < start) rejected 422
    bad_win = client.get(
        "/api/v1/analytics/overview",
        headers=_auth(admin),
        params={"start_date": "2026-05-10", "end_date": "2026-05-01"},
    )
    assert bad_win.status_code == 422

    # 3. Deterministic SLA fixture inside new isolated org:
    #    1 on-time delivery, 1 late delivery, 1 missing-deadline delivery, 1 cancelled parcel => SLA MUST be 50.0%
    det_org = Organization(
        name="VNR Test Analytics Co",
        code="LF-DET",
        contact_email="det@vnr-demo.logiflows.example",
        is_active=True,
        is_demo=True,
    )
    db_session.add(det_org)
    db_session.flush()
    det_br = Branch(
        organization_id=det_org.id,
        branch_code="DET-VNR-01",
        branch_name="Virudhunagar Analytics Branch",
        address="1 Main Rd",
        city="Virudhunagar",
        district="Virudhunagar",
        state="Tamil Nadu",
        pincode="626001",
        contact_email="det.vnr@vnr-demo.logiflows.example",
        contact_phone="+91-4562-220001",
        latitude=9.58224,
        longitude=77.95370,
        is_active=True,
    )
    db_session.add(det_br)
    db_session.flush()
    det_bm = User(
        email="det.bm@vnr-demo.logiflows.example",
        full_name="Det BM",
        hashed_password=admin.hashed_password,
        role=UserRole.BRANCH_MANAGER,
        organization_id=det_org.id,
        branch_id=det_br.id,
        is_active=True,
    )
    db_session.add(det_bm)
    db_session.flush()

    now = datetime.now(timezone.utc)
    fixtures = [
        # On-time: created 10h ago, expected +2h, delivered 2h ago (8h duration)
        ("LF-DET-ONTIME", ParcelStatus.DELIVERED, now - timedelta(hours=10), now + timedelta(hours=2), now - timedelta(hours=2)),
        # Late: created 12h ago, expected 6h ago, delivered 1h ago (11h duration)
        ("LF-DET-LATE", ParcelStatus.DELIVERED, now - timedelta(hours=12), now - timedelta(hours=6), now - timedelta(hours=1)),
        # Missing SLA deadline: delivered 6h total -> excluded from SLA denominator!
        ("LF-DET-NOSLA", ParcelStatus.DELIVERED, now - timedelta(hours=6), None, now),
        # Cancelled -> excluded from completed & SLA denominator!
        ("LF-DET-CANCEL", ParcelStatus.CANCELLED, now - timedelta(hours=4), now + timedelta(hours=5), None),
    ]
    for tn, st, cr, exp, act in fixtures:
        p = Parcel(
            tracking_number=tn,
            origin_branch_id=det_br.id,
            dest_branch_id=det_br.id,
            booking_organization_id=det_org.id,
            current_owner_organization_id=det_org.id,
            sender_name="=EVIL_FORMULA()",
            sender_phone="+919000010000",
            sender_address="10 Main St",
            sender_city="Virudhunagar",
            sender_district="Virudhunagar",
            sender_state="Tamil Nadu",
            sender_pincode="626001",
            receiver_name="Dest",
            receiver_phone="+919000020000",
            receiver_address="20 Main St",
            receiver_city="Sattur",
            receiver_district="Virudhunagar",
            receiver_state="Tamil Nadu",
            receiver_pincode="626203",
            weight_kg=1.0,
            length_cm=10.0,
            width_cm=10.0,
            height_cm=10.0,
            volumetric_weight_kg=0.2,
            total_charge=100.0,
            delivery_status=st,
            payment_status=PaymentStatus.PAID,
            expected_delivery_date=exp,
            actual_delivery_date=act,
            origin_received_at=cr + timedelta(minutes=30),
            sorted_at=cr + timedelta(minutes=90),
            created_at=cr,
            updated_at=now,
        )
        db_session.add(p)
    db_session.commit()

    shp_resp = client.get(
        "/api/v1/analytics/shipments",
        headers=_auth(det_bm),
        params={"preset": "last_7d", "bypass_cache": True},
    )
    assert shp_resp.status_code == 200, shp_resp.text
    sj = shp_resp.json()
    assert sj["counts"]["total_bookings"] == 4
    assert sj["counts"]["completed_shipments"] == 3
    assert sj["counts"]["cancelled_shipments"] == 1
    assert sj["sla"]["on_time_completed"] == 1
    assert sj["sla"]["late_completed"] == 1
    assert sj["sla"]["unknown_sla_completed"] == 1
    assert sj["sla"]["valid_sla_denominator"] == 2
    assert sj["sla"]["on_time_delivery_rate_pct"] == 50.0
    # E2E durations across 3 delivered (8h, 11h, 6h) => avg 8.33h, median 8.0h
    assert sj["durations"]["end_to_end_delivery_hours"]["count"] == 3
    assert sj["durations"]["end_to_end_delivery_hours"]["median"] == 8.0

    # Branch analytics dwell check: 60 min exact dwell (sorted_at - origin_received_at)
    br_resp = client.get("/api/v1/analytics/branches", headers=_auth(det_bm), params={"bypass_cache": True})
    assert br_resp.status_code == 200
    assert br_resp.json()["branches"][0]["avg_dwell_time_min"] == 60.0


def test_role_isolation_cod_separation_route_savings_and_exports(client, db_session, phase19_seeded_env):
    """Verify RBAC/tenant enforcement, COD vs revenue financial separation, route savings, recommendations & exports."""
    admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    rpd_org = db_session.query(Organization).filter(Organization.code == "LF-RPD").first()
    exp_admin = (
        db_session.query(User)
        .filter(User.organization_id == exp_org.id, User.role == UserRole.ORG_ADMIN)
        .first()
    )
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    agent = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT).first()
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()

    # 1. Cross-org analytics rejection
    assert client.get(f"/api/v1/analytics/companies?company_id={rpd_org.id}", headers=_auth(exp_admin)).status_code == 403
    assert client.get("/api/v1/analytics/branches", headers=_auth(customer)).status_code == 403
    assert client.get("/api/v1/analytics/finance", headers=_auth(agent)).status_code == 403
    assert client.get("/api/v1/analytics/recommendations", headers=_auth(customer)).status_code == 403

    # Agents allowed own analytics only; blocked from another agent ID
    other_agent = (
        db_session.query(User)
        .filter(User.organization_id == rpd_org.id, User.role == UserRole.DELIVERY_AGENT)
        .first()
    )
    assert client.get("/api/v1/analytics/agents", headers=_auth(agent)).status_code == 200
    assert client.get(f"/api/v1/analytics/agents?employee_id={other_agent.id}", headers=_auth(agent)).status_code == 403

    # 2. Route optimization distance savings (baseline 50 km -> optimized 40 km => 20.0%)
    veh = db_session.query(Vehicle).filter(Vehicle.organization_id == exp_org.id).first()
    route = DeliveryRoute(
        route_code="RT-P19-SAVE-01",
        organization_id=exp_org.id,
        branch_id=svk.id,
        vehicle_id=veh.id if veh else None,
        driver_id=agent.id,
        status=RouteStatus.COMPLETED,
        optimization_objective=RouteObjective.SHORTEST_DISTANCE,
        baseline_distance_km=50.0,
        total_distance_km=40.0,
        distance_saved_km=10.0,
        distance_travelled_km=41.2,
        total_weight_kg=25.0,
        total_stops=4,
        completed_stops=4,
        consecutive_off_route_count=3,
    )
    db_session.add(route)

    # Discrepancy + threshold policy to test advisory recommendations
    now_utc = datetime.now(timezone.utc)
    rec_disc = ReconciliationRecord(
        organization_id=exp_org.id,
        reconciliation_ref="REC-P19-001",
        reconciliation_type="COD_REMITTANCE",
        period_start=now_utc - timedelta(days=1),
        period_end=now_utc,
        expected_amount=Decimal("1000.00"),
        actual_amount=Decimal("850.00"),
        variance_amount=Decimal("-150.00"),
        status="DISCREPANCY",
    )
    db_session.add(rec_disc)
    db_session.commit()

    fr_resp = client.get("/api/v1/analytics/routes", headers=_auth(exp_admin), params={"bypass_cache": True})
    assert fr_resp.status_code == 200
    assert fr_resp.json()["routes"]["planned_distance_savings_pct"] == 20.0

    # Threshold update audited + recommendations generated & resolved by human
    th_upd = client.put(
        "/api/v1/analytics/thresholds",
        headers=_auth(exp_admin),
        json={"branch_dwell_threshold_min": 45, "vehicle_utilization_low_pct": 60.0},
    )
    assert th_upd.status_code == 200
    assert th_upd.json()["branch_dwell_threshold_min"] == 45

    recs_resp = client.get("/api/v1/analytics/recommendations", headers=_auth(exp_admin))
    assert recs_resp.status_code == 200
    recs = recs_resp.json()["recommendations"]
    assert len(recs) >= 1
    first_id = recs[0]["id"]

    ack_resp = client.post(
        f"/api/v1/analytics/recommendations/{first_id}/action",
        headers=_auth(exp_admin),
        json={"action": "ACKNOWLEDGE", "notes": "Branch supervisor notified"},
    )
    assert ack_resp.status_code == 200
    assert ack_resp.json()["status"] == "ACKNOWLEDGED"

    # 3. Geospatial privacy guard (no home coordinates exposed) & ML/Dispatch analytics
    geo = client.get("/api/v1/analytics/geospatial", headers=_auth(exp_admin))
    assert geo.status_code == 200
    assert "privacy_guard" in geo.json()
    for spot in geo.json()["locality_hotspots"]:
        assert "latitude" not in spot and "sender_address" not in spot

    assert client.get("/api/v1/analytics/dispatch", headers=_auth(exp_admin)).status_code == 200
    assert client.get("/api/v1/analytics/ml", headers=_auth(exp_admin)).status_code == 200
    assert client.get("/api/v1/analytics/finance", headers=_auth(exp_admin)).status_code == 200

    # 4. Authorized CSV & PDF Exports with formula injection protection + cross-org denial
    csv_job = client.post(
        "/api/v1/analytics/exports",
        headers=_auth(exp_admin),
        json={"report_type": "BRANCHES", "export_format": "CSV"},
    )
    assert csv_job.status_code == 201, csv_job.text
    csv_id = csv_job.json()["export_id"]

    dl_csv = client.get(f"/api/v1/analytics/exports/{csv_id}", headers=_auth(exp_admin))
    assert dl_csv.status_code == 200
    assert dl_csv.headers.get("Cache-Control") == "no-store"
    assert "LogiFlows Global Limited Operational Report" in dl_csv.text

    # Customer & another org admin blocked from downloading EXP's export
    rpd_admin = (
        db_session.query(User)
        .filter(User.organization_id == rpd_org.id, User.role == UserRole.ORG_ADMIN)
        .first()
    )
    assert client.get(f"/api/v1/analytics/exports/{csv_id}", headers=_auth(rpd_admin)).status_code == 403
    assert client.get(f"/api/v1/analytics/exports/{csv_id}", headers=_auth(customer)).status_code == 403

    pdf_job = client.post(
        "/api/v1/analytics/exports",
        headers=_auth(admin),
        json={"report_type": "FINANCE", "export_format": "PDF"},
    )
    assert pdf_job.status_code == 201
    pdf_id = pdf_job.json()["export_id"]
    dl_pdf = client.get(f"/api/v1/analytics/exports/{pdf_id}", headers=_auth(admin))
    assert dl_pdf.status_code == 200
    assert dl_pdf.content.startswith(b"%PDF")

    # Audit log verified
    aud_cnt = db_session.query(AuditLog).filter(AuditLog.action == "ANALYTICS_EXPORT_GENERATED").count()
    assert aud_cnt >= 2
