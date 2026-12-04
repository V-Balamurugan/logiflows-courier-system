"""Comprehensive automated test suite for the Centralized Multi-Company Courier & Logistics Ecosystem."""
from __future__ import annotations

import csv
from pathlib import Path

from app.core.security import create_access_token, get_password_hash, verify_password
from app.models.branch import Branch
from app.models.ecosystem import PartnerSettlement
from app.models.enums import (
    OperatingStatus,
    ParcelStatus,
    PaymentStatus,
    ServiceType,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.branch_employee_importer import import_tn_branch_employee_dataset


def _auth(user: User) -> dict:
    token = create_access_token(subject=user.id, role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _ensure_sample_csv(tmp_path: Path) -> Path:
    real_csv = Path.home() / "Downloads" / "LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv"
    if real_csv.exists():
        return real_csv

    p = tmp_path / "LogiFlow_Tamil_Nadu_Branch_Employee_Demo.csv"
    headers = [
        "cin", "company_name", "status", "registered_address", "pincode",
        "demo_city", "district", "state", "latitude", "longitude",
        "service_category_inferred", "is_demo", "branch_id", "branch_name", "branch_code",
        "branch_city", "branch_address", "branch_pincode", "branch_latitude",
        "branch_longitude", "branch_phone", "branch_email", "branch_password",
        "branch_manager_name", "branch_manager_email", "branch_manager_password",
        "operations_staff_name", "operations_staff_email", "operations_staff_password",
        "pickup_agent_name", "pickup_agent_email", "pickup_agent_password",
        "delivery_agent_name", "delivery_agent_email", "delivery_agent_password",
        "default_vehicle_types", "credentials_is_demo", "source_dataset", "generated_notes",
    ]
    rows = [
        [
            "U63000TN2020PTC990001", "ALPHA CHENNAI LOGISTICS PRIVATE LIMITED", "Active",
            "10 Anna Salai, Chennai", "600002", "Chennai", "Chennai", "Tamil Nadu",
            "13.0650", "80.2640", "Courier", "True", "BR-TN-0001",
            "Alpha Chennai Central", "BRTN0001", "Chennai", "10 Anna Salai, Chennai",
            "600002", "13.0650", "80.2640", "+91-44-40000001", "branch.alpha@demo.in",
            "DemoBranchPass#1", "Muthu Alpha", "mgr.alpha@demo.in", "DemoMgrPass#1",
            "Selvi Alpha", "ops.alpha@demo.in", "DemoOpsPass#1",
            "Ravi Alpha", "pick.alpha@demo.in", "DemoPickPass#1",
            "Kumar Alpha", "del.alpha@demo.in", "DemoDelPass#1",
            "BIKE,VAN,TRUCK", "True", "TEST_FIXTURE", "Synthetic test row",
        ],
        [
            "U63000TN2020PTC990002", "BETA MADURAI EXPRESS PRIVATE LIMITED", "Active",
            "25 Bypass Rd, Madurai", "625016", "Madurai", "Madurai", "Tamil Nadu",
            "9.9195", "78.0950", "Courier", "True", "BR-TN-0002",
            "Beta Madurai Hub", "BRTN0002", "Madurai", "25 Bypass Rd, Madurai",
            "625016", "9.9195", "78.0950", "+91-452-4000002", "branch.beta@demo.in",
            "DemoBranchPass#2", "Karthik Beta", "mgr.beta@demo.in", "DemoMgrPass#2",
            "Anitha Beta", "ops.beta@demo.in", "DemoOpsPass#2",
            "Surya Beta", "pick.beta@demo.in", "DemoPickPass#2",
            "Vikram Beta", "del.beta@demo.in", "DemoDelPass#2",
            "BIKE,VAN", "True", "TEST_FIXTURE", "Synthetic test row",
        ],
        [
            "U63000TN2020PTC990003", "GAMMA COIMBATORE FREIGHT PRIVATE LIMITED", "Active",
            "88 Avinashi Rd, Coimbatore", "641018", "Coimbatore", "Coimbatore", "Tamil Nadu",
            "11.0168", "76.9558", "Freight", "True", "BR-TN-0003",
            "Gamma Coimbatore Branch", "BRTN0003", "Coimbatore", "88 Avinashi Rd, Coimbatore",
            "641018", "11.0168", "76.9558", "+91-422-4000003", "branch.gamma@demo.in",
            "DemoBranchPass#3", "Dinesh Gamma", "mgr.gamma@demo.in", "DemoMgrPass#3",
            "Meena Gamma", "ops.gamma@demo.in", "DemoOpsPass#3",
            "Arjun Gamma", "pick.gamma@demo.in", "DemoPickPass#3",
            "Bala Gamma", "del.gamma@demo.in", "DemoDelPass#3",
            "VAN,TRUCK", "True", "TEST_FIXTURE", "Synthetic test row",
        ],
    ]
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)
    return p


def test_csv_importer_dry_run_idempotency_and_credential_security(db_session, client, tmp_path):
    csv_path = _ensure_sample_csv(tmp_path)

    # 1. Dry-run rolls back cleanly with zero DB mutations
    before_branches = db_session.query(Branch).count()
    dry = import_tn_branch_employee_dataset(
        db_session,
        csv_path=str(csv_path),
        max_rows=3,
        dry_run=True,
        enable_demo_orgs=True,
        import_branch_logins=True,
        seed_vehicles=True,
        seed_demo_hubs=True,
    )
    assert dry["dry_run"] is True
    assert dry["rows_scanned"] == 3
    assert db_session.query(Branch).count() == before_branches

    # 2. Live 3-row import creates 3 branches, 12 4-role employees, 3 branch logins, 9 vehicles, 6 hubs
    res1 = import_tn_branch_employee_dataset(
        db_session,
        csv_path=str(csv_path),
        max_rows=3,
        dry_run=False,
        enable_demo_orgs=True,
        import_branch_logins=True,
        seed_vehicles=True,
        seed_demo_hubs=True,
    )
    assert res1["rows_scanned"] == 3
    assert res1["branches_imported"] == 3
    assert res1["employees_imported"] == 12
    assert res1["branch_logins_imported"] == 3
    assert res1["vehicles_generated"] == 9
    assert res1["hubs_generated"] == 6
    assert res1["rejected_count"] == 0

    # 3. Second run is strictly idempotent (0 duplicate branches/employees/vehicles/logins)
    res2 = import_tn_branch_employee_dataset(
        db_session,
        csv_path=str(csv_path),
        max_rows=3,
        dry_run=False,
        enable_demo_orgs=True,
        import_branch_logins=True,
        seed_vehicles=True,
        seed_demo_hubs=True,
    )
    assert res2["organizations_created"] == 0
    assert res2["branches_imported"] == 0
    assert res2["employees_imported"] == 0
    assert res2["branch_logins_imported"] == 0
    assert res2["vehicles_generated"] == 0

    # 4. Bcrypt verification & zero plaintext password storage
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        first_row = next(csv.DictReader(f))
    mgr = db_session.query(User).filter(User.email == first_row["branch_manager_email"].strip().lower()).first()
    desk = db_session.query(User).filter(User.email == first_row["branch_email"].strip().lower()).first()
    assert mgr is not None and desk is not None
    assert mgr.hashed_password.startswith("$2")
    assert mgr.hashed_password != first_row["branch_manager_password"]
    assert verify_password(first_row["branch_manager_password"], mgr.hashed_password)
    assert desk.is_demo_branch_login is True

    # 5. Shared branch desk login cannot perform sensitive governance actions
    res_desk_action = client.post(
        "/api/v1/partners/agreements",
        headers=_auth(desk),
        json={"partner_org_id": mgr.organization_id, "commission_pct": 10.0},
    )
    assert res_desk_action.status_code == 403

    # 6. Demo account cannot manage verified non-demo organization
    prod_org = Organization(
        name="Verified Production Logistics TN",
        code="TN-VERIFIED-PROD-01",
        contact_email="ops@verifiedprod.in",
        onboarding_status="ACTIVE",
        is_active=True,
        is_demo=False,
    )
    db_session.add(prod_org)
    db_session.commit()
    res_cross = client.post(
        "/api/v1/branches",
        headers=_auth(mgr),
        json={
            "organization_id": prod_org.id,
            "branch_code": "HACK-BR-01",
            "branch_name": "Unauthorized Branch",
            "address": "1 Main Rd, Chennai",
            "pincode": "600001",
            "city": "Chennai",
            "contact_email": "h@x.in",
            "contact_phone": "+91-9999999999",
        },
    )
    assert res_cross.status_code == 403

    # Clean up synthetic test-only LogisticsCompany records so global directory count remains 2,238 on CI
    synthetic_cins = ("U63000TN2020PTC990001", "U63000TN2020PTC990002", "U63000TN2020PTC990003")
    db_session.query(Organization).filter(Organization.company_cin.in_(synthetic_cins)).update(
        {Organization.company_cin: None}, synchronize_session=False
    )
    db_session.query(LogisticsCompany).filter(LogisticsCompany.cin.in_(synthetic_cins)).delete(
        synchronize_session=False
    )
    db_session.commit()


def test_platform_onboarding_rbac_and_directory_exclusion(db_session, client, superadmin_headers, orgadmin_headers):
    # Directory-listed company has zero operational Organization initially
    dir_comp = LogisticsCompany(
        cin="U63000TN2021PTC888777",
        company_name="DIR ONLY KANCHI CARRIERS PRIVATE LIMITED",
        service_category="Courier",
        cin_activity_code="53200",
        registration_date="2021-01-15",
        registered_address="42 Gandhi Rd, Kanchipuram",
        pincode="631501",
        district="Kanchipuram",
        state="Tamil Nadu",
        status="Active",
        roc="RoC-Chennai",
        data_source="ROC_TN_DATASET",
        classification_method="CIN_ACTIVITY",
        demo_city="Kanchipuram",
        latitude=12.8342,
        longitude=79.7036,
        gps_method="demo_city_centroid",
        is_demo=False,
    )
    db_session.add(dir_comp)
    db_session.commit()

    # Non-SuperAdmin cannot access platform overview
    assert client.get("/api/v1/platform/overview", headers=orgadmin_headers).status_code == 403
    ov = client.get("/api/v1/platform/overview", headers=superadmin_headers)
    assert ov.status_code == 200
    assert ov.json()["directory_companies_listed"] >= 1

    # Directory-only company must NOT appear in recommendations
    rec_before = client.post(
        "/api/v1/bookings/recommendations",
        headers=superadmin_headers,
        json={"sender_city": "Kanchipuram", "receiver_city": "Chennai", "weight_kg": 2.0, "include_demo": True},
    )
    assert rec_before.status_code == 200
    assert all(r["cin"] != "U63000TN2021PTC888777" for r in rec_before.json()["recommendations"])

    # Onboard directory company -> VERIFICATION_PENDING -> ACTIVE
    onb = client.post(
        "/api/v1/platform/onboarding",
        headers=superadmin_headers,
        json={
            "cin": "U63000TN2021PTC888777",
            "representative_name": "Senthil Kanchi",
            "admin_email": "admin@kanchicarriers.in",
            "admin_full_name": "Senthil Admin",
            "admin_password": "StrongPass#2026",
            "serviceable_districts": ["Kanchipuram", "Chennai"],
            "supported_service_types": ["STANDARD", "EXPRESS"],
            "activate_immediately": False,
        },
    )
    assert onb.status_code == 201
    onb_data = onb.json()
    assert onb_data["onboarding_status"] == "VERIFICATION_PENDING"
    assert onb_data["must_change_password"] is True

    act = client.patch(
        f"/api/v1/platform/onboarding/{onb_data['organization_id']}/status",
        headers=superadmin_headers,
        json={"onboarding_status": "ACTIVE", "representative_verified": True},
    )
    assert act.status_code == 200
    assert act.json()["onboarding_status"] == "ACTIVE"

    # Clean up test-only LogisticsCompany/Org/User so global session directory count remains exactly 2,238
    db_session.query(User).filter(User.email == "admin@kanchicarriers.in").delete()
    db_session.query(Organization).filter(Organization.id == onb_data["organization_id"]).delete()
    db_session.query(LogisticsCompany).filter(LogisticsCompany.cin == "U63000TN2021PTC888777").delete()
    db_session.commit()


def test_single_company_operations_driver_license_and_gst_invoice(db_session, client):
    org_a = Organization(
        name="Single Ops Tiruchirappalli Couriers",
        code="TN-SINGLE-A",
        contact_email="ops@singlea.in",
        onboarding_status="ACTIVE",
        is_active=True,
        is_demo=True,
    )
    db_session.add(org_a)
    db_session.flush()

    br_src = Branch(
        organization_id=org_a.id,
        branch_code="SGA-TRZ",
        branch_name="Single A Trichy Branch",
        address="12 Rockfort Rd, Tiruchirappalli",
        pincode="620001",
        city="Tiruchirappalli",
        district="Tiruchirappalli",
        state="Tamil Nadu",
        country="India",
        contact_email="trz@singlea.in",
        contact_phone="+91-9000011101",
        latitude=10.7905,
        longitude=78.7047,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    br_dst = Branch(
        organization_id=org_a.id,
        branch_code="SGA-SLM",
        branch_name="Single A Salem Branch",
        address="5 Five Roads, Salem",
        pincode="636004",
        city="Salem",
        district="Salem",
        state="Tamil Nadu",
        country="India",
        contact_email="slm@singlea.in",
        contact_phone="+91-9000011102",
        latitude=11.6643,
        longitude=78.1460,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([br_src, br_dst])
    db_session.flush()

    admin_a = User(
        organization_id=org_a.id,
        branch_id=br_src.id,
        email="admin.singlea@demo.in",
        hashed_password=get_password_hash("AdminSingleA#1"),
        full_name="Admin Single A",
        role=UserRole.ORG_ADMIN,
        is_active=True,
        is_demo=True,
    )
    bike_driver = User(
        organization_id=org_a.id,
        branch_id=br_src.id,
        email="bike.driver.a@demo.in",
        hashed_password=get_password_hash("DriverBike#1"),
        full_name="Bike Only Driver",
        role=UserRole.DELIVERY_AGENT,
        licensed_vehicle_types="BIKE",
        is_active=True,
        is_demo=True,
    )
    truck_driver = User(
        organization_id=org_a.id,
        branch_id=br_src.id,
        email="truck.driver.a@demo.in",
        hashed_password=get_password_hash("DriverTruck#1"),
        full_name="Heavy Truck Driver",
        role=UserRole.DELIVERY_AGENT,
        licensed_vehicle_types="VAN,TRUCK",
        is_active=True,
        is_demo=True,
    )
    truck = Vehicle(
        organization_id=org_a.id,
        branch_id=br_src.id,
        vehicle_number="TN-45-DEMO-7701",
        vehicle_code="DEMO-TRK-7701",
        vehicle_type=VehicleType.TRUCK,
        max_weight_kg=5000.0,
        status=VehicleStatus.AVAILABLE,
        is_active=True,
        is_demo=True,
    )
    db_session.add_all([admin_a, bike_driver, truck_driver, truck])
    db_session.commit()

    # Driver license type mismatch rejected (BIKE driver -> TRUCK)
    bad_assign = client.post(
        f"/api/v1/vehicles/{truck.id}/assign-driver",
        headers=_auth(admin_a),
        json={"employee_id": bike_driver.id},
    )
    assert bad_assign.status_code == 400

    # Licensed truck driver succeeds
    good_assign = client.post(
        f"/api/v1/vehicles/{truck.id}/assign-driver",
        headers=_auth(admin_a),
        json={"employee_id": truck_driver.id},
    )
    assert good_assign.status_code == 200
    assert good_assign.json()["assigned_employee_id"] == truck_driver.id

    # Book parcel & generate GST Invoice
    parcel = Parcel(
        tracking_number="LF-TN-ECO-1001",
        booking_organization_id=org_a.id,
        current_owner_organization_id=org_a.id,
        origin_branch_id=br_src.id,
        dest_branch_id=br_dst.id,
        current_branch_id=br_src.id,
        sender_name="Meenakshi Sundaram",
        sender_phone="+91-9842100001",
        sender_address="10 Fort Main Rd",
        sender_city="Tiruchirappalli",
        sender_state="Tamil Nadu",
        sender_pincode="620001",
        receiver_name="Prakash Raj",
        receiver_phone="+91-9842100002",
        receiver_address="40 Five Roads",
        receiver_city="Salem",
        receiver_state="Tamil Nadu",
        receiver_pincode="636004",
        weight_kg=3.0,
        length_cm=30.0,
        width_cm=20.0,
        height_cm=15.0,
        volumetric_weight_kg=1.8,
        service_type=ServiceType.EXPRESS,
        base_charge=120.0,
        weight_charge=105.0,
        service_charge=40.0,
        tax_amount=47.7,
        total_charge=312.7,
        payment_status=PaymentStatus.PAID,
        delivery_status=ParcelStatus.IN_TRANSIT,
        current_custodian_id=admin_a.id,
    )
    db_session.add(parcel)
    db_session.commit()

    inv_res = client.post(f"/api/v1/billing/invoices/{parcel.id}", headers=_auth(admin_a))
    assert inv_res.status_code == 200
    inv = inv_res.json()
    assert inv["invoice_number"].startswith("INV-")
    assert inv["total_inr"] == 312.7
    inv_list = client.get("/api/v1/billing/invoices", headers=_auth(admin_a))
    assert inv_list.status_code == 200
    listed_inv = next((i for i in inv_list.json()["invoices"] if i["invoice_number"] == inv["invoice_number"]), None)
    assert listed_inv is not None
    assert listed_inv["tax_inr"] > 0


def test_inter_company_transfer_unified_tracking_and_settlement_protection(db_session, client):
    org1 = Organization(
        name="Partner Origin Madurai Logistics",
        code="TN-PARTNER-1",
        contact_email="p1@tn.in",
        onboarding_status="ACTIVE",
        supported_service_types="STANDARD,EXPRESS",
        is_active=True,
        is_demo=True,
    )
    org2 = Organization(
        name="Partner Dest Tuticorin Express",
        code="TN-PARTNER-2",
        contact_email="p2@tn.in",
        onboarding_status="ACTIVE",
        supported_service_types="STANDARD,EXPRESS",
        is_active=True,
        is_demo=True,
    )
    db_session.add_all([org1, org2])
    db_session.flush()

    b1 = Branch(
        organization_id=org1.id,
        branch_code="PT1-MDU",
        branch_name="Origin Madurai Depot",
        address="15 Madurai Main",
        pincode="625001",
        city="Madurai",
        district="Madurai",
        state="Tamil Nadu",
        country="India",
        contact_email="mdu@p1.in",
        contact_phone="+91-9000022201",
        latitude=9.9252,
        longitude=78.1198,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    b2 = Branch(
        organization_id=org2.id,
        branch_code="PT2-TUT",
        branch_name="Partner Tuticorin Hub",
        address="22 Harbour Rd, Thoothukudi",
        pincode="628001",
        city="Thoothukudi",
        district="Thoothukudi",
        state="Tamil Nadu",
        country="India",
        contact_email="tut@p2.in",
        contact_phone="+91-9000022202",
        latitude=8.7642,
        longitude=78.1348,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([b1, b2])
    db_session.flush()

    u1 = User(
        organization_id=org1.id,
        branch_id=b1.id,
        email="org1.admin@partner.in",
        hashed_password=get_password_hash("PartnerOne#1"),
        full_name="Partner One Admin",
        role=UserRole.ORG_ADMIN,
        is_active=True,
        is_demo=True,
    )
    u2 = User(
        organization_id=org2.id,
        branch_id=b2.id,
        email="org2.admin@partner.in",
        hashed_password=get_password_hash("PartnerTwo#1"),
        full_name="Partner Two Admin",
        role=UserRole.ORG_ADMIN,
        is_active=True,
        is_demo=True,
    )
    db_session.add_all([u1, u2])
    db_session.flush()

    parcel = Parcel(
        tracking_number="LF-TN-HANDOVER-2026",
        booking_organization_id=org1.id,
        current_owner_organization_id=org1.id,
        origin_branch_id=b1.id,
        dest_branch_id=b2.id,
        current_branch_id=b1.id,
        sender_name="Arun Madurai",
        sender_phone="+91-9842100010",
        sender_address="15 Madurai Main",
        sender_city="Madurai",
        sender_state="Tamil Nadu",
        sender_pincode="625001",
        receiver_name="Siva Thoothukudi",
        receiver_phone="+91-9842100020",
        receiver_address="22 Harbour Rd",
        receiver_city="Thoothukudi",
        receiver_state="Tamil Nadu",
        receiver_pincode="628001",
        weight_kg=4.5,
        length_cm=25.0,
        width_cm=20.0,
        height_cm=15.0,
        volumetric_weight_kg=1.5,
        service_type=ServiceType.EXPRESS,
        base_charge=100.0,
        weight_charge=120.0,
        service_charge=30.0,
        tax_amount=45.0,
        total_charge=295.0,
        payment_status=PaymentStatus.PAID,
        delivery_status=ParcelStatus.IN_TRANSIT,
        current_custodian_id=u1.id,
    )
    db_session.add(parcel)
    db_session.commit()

    # 1. Transfer MUST be rejected before an ACTIVE PartnerAgreement exists
    blocked_tr = client.post(
        "/api/v1/transfers",
        headers=_auth(u1),
        json={"parcel_id": parcel.id, "partner_org_id": org2.id, "to_branch_id": b2.id, "transfer_fee_inr": 140.0},
    )
    assert blocked_tr.status_code == 403

    # 2. Propose & Approve PartnerAgreement
    ag_req = client.post(
        "/api/v1/partners/agreements",
        headers=_auth(u1),
        json={"partner_org_id": org2.id, "commission_pct": 10.0, "allow_last_mile_transfer": True},
    )
    assert ag_req.status_code == 201
    ag_id = ag_req.json()["id"]
    assert ag_req.json()["status"] == "PENDING"

    ag_app = client.post(f"/api/v1/partners/agreements/{ag_id}/respond", headers=_auth(u2), json={"action": "APPROVE"})
    assert ag_app.status_code == 200
    assert ag_app.json()["status"] == "ACTIVE"

    # 3. Recommendation engine recommends org1 -> partner org2 corridor for Madurai -> Thoothukudi
    rec = client.post(
        "/api/v1/bookings/recommendations",
        headers=_auth(u1),
        json={"sender_city": "Madurai", "receiver_city": "Thoothukudi", "weight_kg": 4.5, "preference": "FASTEST"},
    )
    assert rec.status_code == 200
    partner_rec = next((r for r in rec.json()["recommendations"] if r["organization_id"] == org1.id), None)
    assert partner_rec is not None
    assert partner_rec["uses_partner_network"] is True
    assert partner_rec["partner_org_name"] == org2.name

    # 4. Initiate -> Accept -> Dispatch -> Receive Handover
    tr_init = client.post(
        "/api/v1/transfers",
        headers=_auth(u1),
        json={"parcel_id": parcel.id, "partner_org_id": org2.id, "to_branch_id": b2.id, "transfer_fee_inr": 140.0},
    )
    assert tr_init.status_code == 201
    tr_id = tr_init.json()["id"]

    assert client.post(f"/api/v1/transfers/{tr_id}/action", headers=_auth(u2), json={"action": "ACCEPT"}).status_code == 200
    assert client.post(f"/api/v1/transfers/{tr_id}/action", headers=_auth(u1), json={"action": "DISPATCH"}).status_code == 200
    handover = client.post(f"/api/v1/transfers/{tr_id}/action", headers=_auth(u2), json={"action": "RECEIVE_HANDOVER"})
    assert handover.status_code == 200

    # 5. Same tracking number retained; booking org == org1; current owner org == org2
    db_session.expire_all()
    refreshed = db_session.query(Parcel).filter(Parcel.id == parcel.id).first()
    assert refreshed.tracking_number == "LF-TN-HANDOVER-2026"
    assert refreshed.booking_organization_id == org1.id
    assert refreshed.current_owner_organization_id == org2.id
    assert refreshed.current_branch_id == b2.id

    pub = client.get("/api/v1/tracking/public/LF-TN-HANDOVER-2026/journey")
    assert pub.status_code == 200
    pub_json = pub.json()
    assert pub_json["booking_company_name"] == org1.name
    assert pub_json["current_owner_company_name"] == org2.name
    assert len(pub_json["inter_company_transfers"]) == 1
    assert pub_json["inter_company_transfers"][0]["status"] == "RECEIVED_BY_PARTNER"

    # 6. Partner Settlement lifecycle + Duplicate Payout Protection (409)
    settlement = db_session.query(PartnerSettlement).filter(PartnerSettlement.transfer_id == tr_id).first()
    assert settlement is not None
    assert client.post(f"/api/v1/billing/settlements/{settlement.id}/action", headers=_auth(u1), json={"action": "APPROVE"}).status_code == 200
    assert client.post(f"/api/v1/billing/settlements/{settlement.id}/action", headers=_auth(u1), json={"action": "SETTLE"}).status_code == 200
    dup_settle = client.post(f"/api/v1/billing/settlements/{settlement.id}/action", headers=_auth(u1), json={"action": "SETTLE"})
    assert dup_settle.status_code == 409


def test_pricing_ai_notifications_and_b2b_integration_idempotency(db_session, client, superadmin_headers):
    org_i = Organization(
        name="B2B Tech & AI Freight TN",
        code="TN-B2B-AI-1",
        contact_email="b2b@tn.in",
        onboarding_status="ACTIVE",
        supported_service_types="STANDARD,EXPRESS",
        is_active=True,
        is_demo=False,
    )
    db_session.add(org_i)
    db_session.flush()
    b_chn = Branch(
        organization_id=org_i.id,
        branch_code="B2B-CHN",
        branch_name="B2B Chennai Hub",
        address="100 Guindy, Chennai",
        pincode="600032",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_email="chn@b2b.in",
        contact_phone="+91-9000033301",
        latitude=13.0067,
        longitude=80.2206,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    b_cbe = Branch(
        organization_id=org_i.id,
        branch_code="B2B-CBE",
        branch_name="B2B Coimbatore Hub",
        address="50 Peelamedu, Coimbatore",
        pincode="641004",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        country="India",
        contact_email="cbe@b2b.in",
        contact_phone="+91-9000033302",
        latitude=11.0283,
        longitude=77.0273,
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add_all([b_chn, b_cbe])
    db_session.flush()
    admin_i = User(
        organization_id=org_i.id,
        branch_id=b_chn.id,
        email="admin.b2b@tn.in",
        hashed_password=get_password_hash("B2BAdmin#1"),
        full_name="B2B Admin",
        role=UserRole.ORG_ADMIN,
        is_active=True,
        is_demo=False,
    )
    db_session.add(admin_i)
    db_session.commit()

    # 1. Company pricing rule customization
    pr_res = client.post(
        "/api/v1/billing/pricing-rules",
        headers=_auth(admin_i),
        json={"service_type": "EXPRESS", "base_charge_inr": 50.0, "per_kg_rate_inr": 20.0, "per_km_rate_inr": 0.5, "estimated_sla_days": 1},
    )
    assert pr_res.status_code == 200
    rec = client.post(
        "/api/v1/bookings/recommendations",
        headers=_auth(admin_i),
        json={"sender_city": "Chennai", "receiver_city": "Coimbatore", "weight_kg": 2.0, "preference": "LOWEST_PRICE"},
    )
    assert rec.status_code == 200
    matched = next((r for r in rec.json()["recommendations"] if r["organization_id"] == org_i.id), None)
    assert matched is not None
    assert matched["pricing_source"] == "COMPANY_CONFIGURED_TARIFF"

    # 2. B2B External Integration idempotent sync
    integ_res = client.post(
        "/api/v1/integrations",
        headers=_auth(admin_i),
        json={"provider_name": "Zoho Commerce TN", "base_url": "https://api.example-partner.in/v1"},
    )
    assert integ_res.status_code == 201
    integ_id = integ_res.json()["id"]
    payload = {
        "external_reference": "ORD-ZOHO-9001",
        "idempotency_key": "IDEMP-ZOHO-9001",
        "sender_name": "Vani Exports",
        "sender_phone": "+91-9840100001",
        "sender_address": "100 Guindy Industrial Estate",
        "sender_city": "Chennai",
        "sender_pincode": "600032",
        "receiver_name": "Kumar Textiles",
        "receiver_phone": "+91-9840100002",
        "receiver_address": "50 Peelamedu Main",
        "receiver_city": "Coimbatore",
        "receiver_pincode": "641004",
        "weight_kg": 3.5,
    }
    sync1 = client.post(f"/api/v1/integrations/{integ_id}/sync-shipment", headers=_auth(admin_i), json=payload)
    assert sync1.status_code == 200
    assert sync1.json()["status"] == "SYNCED"
    tn = sync1.json()["tracking_number"]

    sync2 = client.post(f"/api/v1/integrations/{integ_id}/sync-shipment", headers=_auth(admin_i), json=payload)
    assert sync2.status_code == 200
    assert sync2.json()["status"] == "IDEMPOTENT_REPLAY"
    assert sync2.json()["tracking_number"] == tn

    # 3. AI Model Training + Risk Insights + Utilization + Notifications
    tr_ai = client.post("/api/v1/ai/models/train", headers=superadmin_headers)
    assert tr_ai.status_code == 200
    assert "version" in tr_ai.json()

    ins = client.get(f"/api/v1/ai/shipments/{tn}/insights", headers=_auth(admin_i))
    assert ins.status_code == 200
    assert 0.0 <= ins.json()["delay_risk_score"] <= 100.0

    util = client.get("/api/v1/ai/utilization", headers=_auth(admin_i))
    assert util.status_code == 200
    assert "total_active_vehicles" in util.json()

    notifs = client.get("/api/v1/notifications", headers=_auth(admin_i))
    assert notifs.status_code == 200
    assert "notifications" in notifs.json()
