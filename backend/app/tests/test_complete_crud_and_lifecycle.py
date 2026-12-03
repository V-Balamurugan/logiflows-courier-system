"""Automated tests for Complete CRUD, Safe Deletion, RBAC Scopes, Parcel Edits & Agent Route Optimization."""
from __future__ import annotations

import uuid

from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.branch import Branch
from app.models.enums import ParcelStatus, RouteObjective, RouteStatus, RouteStopType, UserRole, VehicleType
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User


def _headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def test_complete_company_and_organization_crud_safe_delete_and_audit(db_session, client, superadmin_headers, orgadmin_headers):
    uid = uuid.uuid4().hex[:6].upper()

    # 1. Super Admin creates unused company + organization
    comp_res = client.post(
        "/api/v1/centralized/companies",
        headers=superadmin_headers,
        json={
            "cin": f"U63030TN2026PTC{uid}",
            "company_name": f"Test TN Carrier {uid}",
            "service_category": "Courier",
            "registered_address": "10 Anna Salai, Guindy",
            "pincode": "600032",
            "city": "Chennai",
            "district": "Chennai",
            "contact_email": f"ops_{uid.lower()}@carrier.in",
            "contact_phone": "9840012345",
        },
    )
    assert comp_res.status_code == 201
    comp_id = comp_res.json()["id"]
    org_id = comp_res.json()["organization_id"]

    # 2. Update company via PATCH /centralized/companies/{id}
    upd_res = client.patch(
        f"/api/v1/centralized/companies/{comp_id}",
        headers=superadmin_headers,
        json={"service_category": "Express Logistics", "city": "Madurai", "district": "Madurai"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["district"] == "Madurai"

    # 3. Org Admin from another company is blocked from updating unrelated company/org
    bad_upd = client.patch(
        f"/api/v1/organizations/{org_id}",
        headers=orgadmin_headers,
        json={"name": "Hijacked Name"},
    )
    assert bad_upd.status_code in (403, 404)

    # 4. Paginated /centralized/organizations returns created organization
    list_orgs = client.get(f"/api/v1/centralized/organizations?search={uid}", headers=superadmin_headers)
    assert list_orgs.status_code == 200
    assert list_orgs.json()["total"] >= 1

    # 5. Safe delete rejects company/org when a branch dependency exists, succeeds once unused
    unused_org = client.post(
        "/api/v1/organizations",
        headers=superadmin_headers,
        json={
            "name": f"Unused Org {uid}",
            "code": f"UNU-{uid}",
            "contact_email": f"unu_{uid.lower()}@logiflows.in",
        },
    )
    assert unused_org.status_code == 201
    unused_id = unused_org.json()["id"]

    del_unused = client.delete(f"/api/v1/organizations/{unused_id}", headers=superadmin_headers)
    assert del_unused.status_code == 200
    assert del_unused.json()["deleted"] is True

    # Organization 1 has branches/users -> hard delete must fail with 409 Conflict
    del_used = client.delete("/api/v1/organizations/1", headers=superadmin_headers)
    assert del_used.status_code == 409

    # Cleanup unused created company
    del_comp = client.delete(f"/api/v1/centralized/companies/{comp_id}", headers=superadmin_headers)
    assert del_comp.status_code == 200

    # Verify AuditLog entries were created
    audit_entries = (
        db_session.query(AuditLog)
        .filter(AuditLog.action.in_(["COMPANY_CREATED", "COMPANY_UPDATED", "ORGANIZATION_DELETED"]))
        .all()
    )
    assert len(audit_entries) >= 3


def test_branch_employee_vehicle_crud_rbac_and_history_protection(
    db_session, client, superadmin_headers, branchmanager_headers
):
    uid = uuid.uuid4().hex[:5].upper()

    # 1. Create a fresh Branch & Stationed Vehicle & Unused Employee under Org 1
    br_res = client.post(
        "/api/v1/branches",
        headers=superadmin_headers,
        json={
            "organization_id": 1,
            "branch_code": f"CRUD-{uid}",
            "branch_name": f"Salem CRUD Branch {uid}",
            "address": "12 Five Roads",
            "pincode": "636004",
            "city": "Salem",
            "district": "Salem",
            "state": "Tamil Nadu",
            "contact_email": f"br_{uid.lower()}@logiflows.in",
            "contact_phone": "9840098765",
            "latitude": 11.6643,
            "longitude": 78.1460,
        },
    )
    assert br_res.status_code == 201
    branch_id = br_res.json()["id"]

    # Update branch & activate/deactivate
    upd_br = client.patch(
        f"/api/v1/branches/{branch_id}",
        headers=superadmin_headers,
        json={"branch_name": f"Salem Updated Branch {uid}"},
    )
    assert upd_br.status_code == 200
    assert "Updated" in upd_br.json()["branch_name"]

    deact_br = client.post(f"/api/v1/branches/{branch_id}/deactivate", headers=superadmin_headers)
    assert deact_br.status_code == 200
    act_br = client.post(f"/api/v1/branches/{branch_id}/activate", headers=superadmin_headers)
    assert act_br.status_code == 200

    # Branch manager is denied from orgadmin PUT/PATCH /branches/{id} (403) and cannot touch unrelated branch operations (404)
    bm_bad = client.patch(
        f"/api/v1/branches/{branch_id}",
        headers=branchmanager_headers,
        json={"branch_name": "Unauthorized Change"},
    )
    assert bm_bad.status_code == 403
    bm_ops_bad = client.patch(
        f"/api/v1/branches/{branch_id}/operations",
        headers=branchmanager_headers,
        json={"contact_phone": "9999999999"},
    )
    assert bm_ops_bad.status_code == 404

    # 2. Employee CRUD + Deactivate (revokes session) + Delete Unused
    emp_res = client.post(
        "/api/v1/employees",
        headers=superadmin_headers,
        json={
            "email": f"emp_{uid.lower()}@logiflows.in",
            "full_name": f"Agent Test {uid}",
            "role": "DELIVERY_AGENT",
            "branch_id": branch_id,
            "organization_id": 1,
        },
    )
    assert emp_res.status_code == 201
    emp_id = emp_res.json()["id"]

    deact_emp = client.post(f"/api/v1/employees/{emp_id}/deactivate", headers=superadmin_headers)
    assert deact_emp.status_code == 200
    assert deact_emp.json()["is_active"] is False

    del_emp = client.delete(f"/api/v1/employees/{emp_id}", headers=superadmin_headers)
    assert del_emp.status_code == 200
    assert del_emp.json()["deleted"] is True

    # 3. Vehicle CRUD + Deactivate + Hard-delete unused
    veh_res = client.post(
        "/api/v1/vehicles",
        headers=superadmin_headers,
        json={
            "organization_id": 1,
            "branch_id": branch_id,
            "vehicle_number": f"TN30ZZ{uid[:4]}",
            "vehicle_type": "VAN",
            "model": "Tata Ace",
            "max_weight_kg": 750,
            "max_volume_cbm": 6.0,
        },
    )
    assert veh_res.status_code == 201
    veh_id = veh_res.json()["id"]

    upd_veh = client.patch(
        f"/api/v1/vehicles/{veh_id}",
        headers=superadmin_headers,
        json={"model": "Tata Ace Gold", "max_weight_kg": 850},
    )
    assert upd_veh.status_code == 200
    assert upd_veh.json()["model"] == "Tata Ace Gold"

    deact_veh = client.post(f"/api/v1/vehicles/{veh_id}/deactivate", headers=superadmin_headers)
    assert deact_veh.status_code == 200
    assert deact_veh.json()["is_active"] is False

    del_veh = client.delete(f"/api/v1/vehicles/{veh_id}", headers=superadmin_headers)
    assert del_veh.status_code == 200
    assert del_veh.json()["deleted"] is True


def test_customer_crud_anonymization_eligible_order_edit_and_agent_route_optimize(
    db_session, client, superadmin_headers
):
    uid = uuid.uuid4().hex[:6].lower()

    # 1. Create Customer via Admin CRUD -> /centralized/customers -> Edit -> Delete Unused
    c_create = client.post(
        "/api/v1/customers",
        headers=superadmin_headers,
        json={
            "email": f"cust_{uid}@buyer.in",
            "full_name": f"Kavitha Buyer {uid}",
            "phone": "9841012345",
            "company_name": "Kavitha Textiles",
            "gst_number": "33AAACR1234F1Z5",
        },
    )
    assert c_create.status_code == 201
    cust_id = c_create.json()["id"]

    c_list = client.get(f"/api/v1/centralized/customers?search={uid}", headers=superadmin_headers)
    assert c_list.status_code == 200
    assert c_list.json()["total"] == 1

    c_edit = client.patch(
        f"/api/v1/customers/{cust_id}",
        headers=superadmin_headers,
        json={"full_name": f"Kavitha Updated {uid}", "default_pickup_address": "RS Puram, Coimbatore"},
    )
    assert c_edit.status_code == 200
    assert "Updated" in c_edit.json()["full_name"]

    c_del = client.delete(f"/api/v1/customers/{cust_id}", headers=superadmin_headers)
    assert c_del.status_code == 200
    assert c_del.json()["deleted"] is True

    # 2. Isolated Customer with parcel history gets anonymized instead of cascade-deleted
    c_hist_res = client.post(
        "/api/v1/customers",
        headers=superadmin_headers,
        json={"email": f"hist_{uid}@buyer.in", "full_name": f"History Buyer {uid}"},
    )
    assert c_hist_res.status_code == 201
    c_hist_id = c_hist_res.json()["id"]
    c_hist_user = db_session.query(User).filter(User.id == c_hist_id).first()
    hist_headers = _headers(c_hist_user)

    branch = db_session.query(Branch).first()
    p = Parcel(
        tracking_number=f"LF-2026-{uid.upper()}",
        customer_id=c_hist_user.id,
        origin_branch_id=branch.id,
        dest_branch_id=branch.id,
        sender_name="Sender Co",
        sender_phone="9840011111",
        sender_address="12 Main Rd",
        sender_city="Chennai",
        sender_state="Tamil Nadu",
        sender_pincode="600001",
        receiver_name="Original Receiver",
        receiver_phone="9840022222",
        receiver_address="45 Cross Rd",
        receiver_city="Madurai",
        receiver_state="Tamil Nadu",
        receiver_pincode="625001",
        weight_kg=2.0,
        length_cm=20,
        width_cm=15,
        height_cm=10,
        volumetric_weight_kg=0.6,
        total_charge=180.0,
        delivery_status=ParcelStatus.BOOKED,
    )
    db_session.add(p)
    db_session.commit()

    # 3. Customer can update eligible BOOKED parcel before pickup
    upd_ok = client.patch(
        f"/api/v1/parcels/{p.tracking_number}",
        headers=hist_headers,
        json={"receiver_name": "Updated Consignee Name", "notes": "Deliver after 3 PM"},
    )
    assert upd_ok.status_code == 200
    assert upd_ok.json()["receiver_name"] == "Updated Consignee Name"

    # Once picked up / in transit, customer edit is blocked with 409 Conflict
    p.delivery_status = ParcelStatus.IN_TRANSIT
    db_session.commit()
    upd_blocked = client.patch(
        f"/api/v1/parcels/{p.tracking_number}",
        headers=hist_headers,
        json={"receiver_address": "Sneaky Redirect"},
    )
    assert upd_blocked.status_code == 409

    # Deleting customer with parcel history anonymizes PII instead of deleting parcels
    anon_res = client.delete(f"/api/v1/customers/{c_hist_user.id}", headers=superadmin_headers)
    assert anon_res.status_code == 200
    assert anon_res.json()["anonymized"] is True
    assert anon_res.json()["deleted"] is False

    # 4. Isolated Delivery Agent can optimize ONLY their assigned route via /driver-optimize
    ag_create = client.post(
        "/api/v1/employees",
        headers=superadmin_headers,
        json={
            "email": f"ag_{uid}@logiflows.in",
            "full_name": f"Isolated Driver {uid}",
            "role": "DELIVERY_AGENT",
            "branch_id": branch.id,
            "organization_id": branch.organization_id,
        },
    )
    assert ag_create.status_code == 201
    ag_user = db_session.query(User).filter(User.id == ag_create.json()["id"]).first()
    ag_headers = _headers(ag_user)

    assigned_route = DeliveryRoute(
        route_code=f"RTE-AG-{uid.upper()}",
        organization_id=branch.organization_id,
        branch_id=branch.id,
        driver_id=ag_user.id,
        status=RouteStatus.DISPATCHED,
        is_active_dispatch=True,
        optimization_objective=RouteObjective.FASTEST,
        start_latitude=float(branch.latitude or 13.08),
        start_longitude=float(branch.longitude or 80.27),
        total_stops=2,
    )
    db_session.add(assigned_route)
    db_session.flush()
    db_session.add_all(
        [
            RouteStop(
                route_id=assigned_route.id,
                stop_type=RouteStopType.DELIVERY,
                sequence_order=1,
                location_name="Stop A",
                latitude=13.04,
                longitude=80.25,
            ),
            RouteStop(
                route_id=assigned_route.id,
                stop_type=RouteStopType.DELIVERY,
                sequence_order=2,
                location_name="Stop B",
                latitude=13.09,
                longitude=80.21,
            ),
        ]
    )
    db_session.commit()

    opt_res = client.post(
        f"/api/v1/routes/{assigned_route.id}/driver-optimize",
        headers=ag_headers,
        json={"objective": "SHORTEST_DISTANCE", "provider": "local"},
    )
    assert opt_res.status_code == 200
    assert opt_res.json()["route_code"] == assigned_route.route_code

    # Clean up route & isolated parcel so shared session DB stays pristine
    db_session.refresh(assigned_route)
    assigned_route.status = RouteStatus.COMPLETED
    assigned_route.is_active_dispatch = False
    p.delivery_status = ParcelStatus.DELIVERED
    db_session.commit()


def test_superadmin_explicit_org_branch_and_hub_creation(db_session, client, superadmin_headers):
    uid = uuid.uuid4().hex[:6].upper()
    org_res = client.post(
        "/api/v1/organizations",
        headers=superadmin_headers,
        json={
            "name": f"TN Explicit Carrier {uid}",
            "code": f"TNEX-{uid}",
            "contact_email": f"ops_{uid.lower()}@carrier.in",
        },
    )
    assert org_res.status_code == 201
    target_org_id = org_res.json()["id"]

    # Super Admin with an explicit payload organization_id overrides X-Organization-Id=1
    hdrs = {**superadmin_headers, "X-Organization-Id": "1"}
    hub_res = client.post(
        "/api/v1/branches",
        headers=hdrs,
        json={
            "organization_id": target_org_id,
            "branch_code": f"TNHUB-{uid}",
            "branch_name": f"Coimbatore Regional Hub {uid}",
            "is_hub": True,
            "hub_type": "REGIONAL_HUB",
            "handling_capacity_kg": 8000,
            "address": "Avinashi Road Logistics Park",
            "pincode": "641014",
            "city": "Coimbatore",
            "district": "Coimbatore",
            "state": "Tamil Nadu",
            "country": "India",
            "contact_email": f"hub_{uid.lower()}@carrier.in",
            "contact_phone": "9842212345",
            "latitude": 11.0168,
            "longitude": 76.9558,
        },
    )
    assert hub_res.status_code == 201
    hub_data = hub_res.json()
    assert hub_data["organization_id"] == target_org_id
    assert hub_data["is_hub"] is True

    br_res = client.post(
        "/api/v1/branches",
        headers=hdrs,
        json={
            "organization_id": target_org_id,
            "branch_code": f"TNBR-{uid}",
            "branch_name": f"RS Puram Local Branch {uid}",
            "is_hub": False,
            "parent_hub_id": hub_data["id"],
            "address": "DB Road, RS Puram",
            "pincode": "641002",
            "city": "Coimbatore",
            "district": "Coimbatore",
            "state": "Tamil Nadu",
            "country": "India",
            "contact_email": f"br_{uid.lower()}@carrier.in",
            "contact_phone": "9842212346",
            "latitude": 11.0085,
            "longitude": 76.9499,
        },
    )
    assert br_res.status_code == 201
    br_data = br_res.json()
    assert br_data["organization_id"] == target_org_id
    assert br_data["parent_hub_id"] == hub_data["id"]

    # Clean up test facilities & organization
    client.delete(f"/api/v1/branches/{br_data['id']}", headers=superadmin_headers)
    client.delete(f"/api/v1/branches/{hub_data['id']}", headers=superadmin_headers)
    db_session.query(Branch).filter(Branch.id.in_([br_data["id"], hub_data["id"]])).delete(synchronize_session=False)
    db_session.query(Organization).filter(Organization.id == target_org_id).delete(synchronize_session=False)
    db_session.commit()
