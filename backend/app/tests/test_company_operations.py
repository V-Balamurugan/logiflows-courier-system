"""Tests for company-based operational hierarchy, hubs, vehicles, employees, TN demo seeder, and provenance."""
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_password_hash
from app.models.branch import Branch
from app.models.enums import OperatingStatus, UserRole, VehicleStatus, VehicleType
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.demo_seed_service import seed_tamil_nadu_demo_network


def _auth_header(user: User) -> dict:
    token = create_access_token(user.id, user.role.value)
    return {"Authorization": f"Bearer {token}"}


def _seed_sample_tn_couriers(db: Session) -> None:
    """Import actual CSV records if empty so exact 2,238 dataset invariants stay intact."""
    from app.services import tamil_nadu_company_service as tn_service

    if db.query(LogisticsCompany).count() == 0:
        tn_service.import_tamil_nadu_companies(db)


def test_deterministic_tn_demo_seed_idempotent_and_non_destructive(db_session: Session):
    _seed_sample_tn_couriers(db_session)

    # Create a verified branch before seeding to verify non-destructive guard
    verified_org = db_session.query(Organization).first()
    verified_branch = db_session.query(Branch).filter(Branch.organization_id == verified_org.id).first()
    original_name = verified_branch.branch_name

    stats1 = seed_tamil_nadu_demo_network(
        db_session,
        companies_count=2,
        branches_per_company=2,
        hubs_per_company=1,
        employees_per_branch=2,
        vehicles_per_branch=2,
        shipments_count=4,
    )
    assert stats1["companies_seeded"] == 2
    assert stats1["hubs_seeded"] == 1  # Company #2 intentionally omits hubs to verify hub-optional support
    assert stats1["branches_seeded"] == 4
    assert stats1["shipments_seeded"] == 4

    # Verified branch untouched
    db_session.refresh(verified_branch)
    assert verified_branch.branch_name == original_name
    assert verified_branch.is_demo is False

    # Re-running is strictly idempotent
    stats2 = seed_tamil_nadu_demo_network(
        db_session,
        companies_count=2,
        branches_per_company=2,
        hubs_per_company=1,
        employees_per_branch=2,
        vehicles_per_branch=2,
        shipments_count=4,
    )
    assert stats2["companies_seeded"] == 0
    assert stats2["branches_seeded"] == 0
    assert stats2["vehicles_seeded"] == 0


def test_company_context_scoping_and_cross_org_protection(client: TestClient, db_session: Session):
    _seed_sample_tn_couriers(db_session)
    seed_tamil_nadu_demo_network(db_session, companies_count=2, branches_per_company=1, hubs_per_company=1)

    super_admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    org_admin = db_session.query(User).filter(User.role == UserRole.ORG_ADMIN).first()
    demo_org = db_session.query(Organization).filter(Organization.code == "TN-DEMO-01").first()

    # Super admin can inspect authorized companies and switch context via X-Organization-Id
    auth_res = client.get("/api/v1/organizations/authorized", headers=_auth_header(super_admin))
    assert auth_res.status_code == 200
    codes = [o["code"] for o in auth_res.json()]
    assert "TN-DEMO-01" in codes

    br_res = client.get(
        "/api/v1/branches",
        headers={**_auth_header(super_admin), "X-Organization-Id": str(demo_org.id)},
    )
    assert br_res.status_code == 200
    assert all(b["organization_id"] == demo_org.id for b in br_res.json())

    # Org admin is forbidden from overriding X-Organization-Id to another company
    forbid_res = client.get(
        "/api/v1/branches",
        headers={**_auth_header(org_admin), "X-Organization-Id": str(demo_org.id)},
    )
    assert forbid_res.status_code == 403


def test_branch_tn_validation_hub_assignment_and_suggestion(client: TestClient, db_session: Session):
    _seed_sample_tn_couriers(db_session)
    seed_tamil_nadu_demo_network(db_session, companies_count=2, branches_per_company=2, hubs_per_company=1)

    super_admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    demo_org = db_session.query(Organization).filter(Organization.code == "TN-DEMO-01").first()
    demo_org2 = db_session.query(Organization).filter(Organization.code == "TN-DEMO-02").first()
    hdrs = {**_auth_header(super_admin), "X-Organization-Id": str(demo_org.id)}

    # Reject coordinates outside Tamil Nadu when state == Tamil Nadu
    bad_br = client.post(
        "/api/v1/branches",
        headers=hdrs,
        json={
            "branch_code": "BADTN01",
            "branch_name": "Outside TN Test",
            "address": "Connaught Place, New Delhi",
            "pincode": "110001",
            "city": "New Delhi",
            "state": "Tamil Nadu",
            "contact_email": "bad@logiflows.example",
            "contact_phone": "+91 9800000001",
            "latitude": 28.6139,
            "longitude": 77.2090,
        },
    )
    assert bad_br.status_code == 422

    # Valid TN local branch
    ok_br = client.post(
        "/api/v1/branches",
        headers=hdrs,
        json={
            "branch_code": "TNCHE99",
            "branch_name": "Tambaram Dispatch Hub",
            "is_hub": False,
            "address": "GST Road, Tambaram, Chennai",
            "pincode": "600045",
            "city": "Chennai",
            "district": "Chengalpattu",
            "state": "Tamil Nadu",
            "contact_email": "tambaram@logiflows.example",
            "contact_phone": "+91 98400 99999",
            "latitude": 12.9249,
            "longitude": 80.1000,
        },
    )
    assert ok_br.status_code == 201
    branch_id = ok_br.json()["id"]

    # Suggest intra-company hubs (road distance + capacity scoring)
    sug_res = client.get(f"/api/v1/branches/{branch_id}/suggest-hub", headers=hdrs)
    assert sug_res.status_code == 200
    assert len(sug_res.json()) >= 1
    hub_id = sug_res.json()[0]["hub_id"]

    # Assign to intra-company hub
    assign_res = client.post(
        f"/api/v1/branches/{branch_id}/assign-hub",
        headers=hdrs,
        json={"parent_hub_id": hub_id},
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["parent_hub_id"] == hub_id

    # Cross-company hub assignment blocked
    foreign_hub = Branch(
        organization_id=demo_org2.id,
        branch_code="FORHUB01",
        branch_name="Foreign Hub",
        is_hub=True,
        address="Coimbatore",
        pincode="641012",
        city="Coimbatore",
        state="Tamil Nadu",
        contact_email="fh@logiflows.example",
        contact_phone="9842211111",
        operating_status=OperatingStatus.ACTIVE,
        is_active=True,
    )
    db_session.add(foreign_hub)
    db_session.commit()
    cross_res = client.post(
        f"/api/v1/branches/{branch_id}/assign-hub",
        headers=hdrs,
        json={"parent_hub_id": foreign_hub.id},
    )
    assert cross_res.status_code == 403

    # Branch 5-tab details endpoint works
    det_res = client.get(f"/api/v1/branches/{branch_id}/details", headers=hdrs)
    assert det_res.status_code == 200
    assert det_res.json()["connected_hub"]["id"] == hub_id


def test_employee_filters_and_vehicle_driver_conflict_validation(client: TestClient, db_session: Session):
    _seed_sample_tn_couriers(db_session)
    seed_tamil_nadu_demo_network(db_session, companies_count=1, branches_per_company=1, hubs_per_company=1)

    super_admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    demo_org = db_session.query(Organization).filter(Organization.code == "TN-DEMO-01").first()
    branch = db_session.query(Branch).filter(Branch.organization_id == demo_org.id, Branch.is_hub.is_(False)).first()
    hdrs = {**_auth_header(super_admin), "X-Organization-Id": str(demo_org.id)}

    # Create employee with designation + availability filter test
    emp_res = client.post(
        "/api/v1/employees",
        headers=hdrs,
        json={
            "email": "driver.tn.verify@logiflows.example",
            "full_name": "Arun TN Driver",
            "role": "DELIVERY_AGENT",
            "employee_code": "EMP-TN-77",
            "designation": "Driver",
            "department": "Fleet",
            "availability_status": "AVAILABLE",
            "branch_id": branch.id,
        },
    )
    assert emp_res.status_code == 201
    driver_id = emp_res.json()["id"]

    filter_res = client.get(
        "/api/v1/employees?designation=Driver&search=Arun",
        headers=hdrs,
    )
    assert filter_res.status_code == 200
    assert any(u["id"] == driver_id for u in filter_res.json())

    # Create vehicle with expanded VehicleType (MINI_TRUCK) & assign driver
    v1_res = client.post(
        "/api/v1/vehicles",
        headers=hdrs,
        json={
            "vehicle_number": "TNDEMO9901",
            "vehicle_type": "MINI_TRUCK",
            "model": "Demo Mini Truck",
            "max_weight_kg": 1500,
            "branch_id": branch.id,
            "is_demo": True,
        },
    )
    assert v1_res.status_code == 201
    v1_id = v1_res.json()["id"]

    assign1 = client.post(
        f"/api/v1/vehicles/{v1_id}/assign-driver",
        headers=hdrs,
        json={"employee_id": driver_id},
    )
    assert assign1.status_code == 200
    assert assign1.json()["assigned_driver_name"] == "Arun TN Driver"

    # Put v1 in IN_TRANSIT -> assigning same driver to another vehicle is blocked (409)
    v1_obj = db_session.query(Vehicle).filter(Vehicle.id == v1_id).first()
    v1_obj.status = VehicleStatus.IN_TRANSIT
    db_session.commit()

    v2 = Vehicle(
        organization_id=demo_org.id,
        branch_id=branch.id,
        vehicle_number="TNDEMO9902",
        vehicle_type=VehicleType.SCOOTER,
        max_weight_kg=35.0,
        status=VehicleStatus.AVAILABLE,
        is_demo=True,
    )
    db_session.add(v2)
    db_session.commit()

    dup_assign = client.post(
        f"/api/v1/vehicles/{v2.id}/assign-driver",
        headers=hdrs,
        json={"employee_id": driver_id},
    )
    assert dup_assign.status_code == 409

    # Off-duty driver cannot be assigned
    off_driver = User(
        organization_id=demo_org.id,
        branch_id=branch.id,
        email="offduty.driver@logiflows.example",
        hashed_password=get_password_hash("Pass@123"),
        full_name="Off Duty Driver",
        role=UserRole.DELIVERY_AGENT,
        availability_status="OFF_DUTY",
        is_active=True,
    )
    db_session.add(off_driver)
    db_session.commit()
    off_res = client.post(
        f"/api/v1/vehicles/{v2.id}/assign-driver",
        headers=hdrs,
        json={"employee_id": off_driver.id},
    )
    assert off_res.status_code == 409
