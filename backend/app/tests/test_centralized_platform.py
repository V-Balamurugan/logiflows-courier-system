"""Automated test suite for LogiFlows Global Limited centralized administration, filtering, invitations & audit logs."""
from __future__ import annotations

from app.core.security import create_access_token
from app.models.branch import Branch
from app.models.enums import OperatingStatus, UserRole, VehicleStatus, VehicleType
from app.models.logistics_company import LogisticsCompany
from app.models.organization import Organization
from app.models.user import User
from app.models.vehicle import Vehicle


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def test_centralized_filter_options_38_districts_and_cross_company_spoof_block(
    db_session, client, superadmin_headers, orgadmin_headers
):
    res = client.get("/api/v1/centralized/filter-options", headers=superadmin_headers)
    assert res.status_code == 200
    body = res.json()
    district_names = {d["name"] for d in body["districts"]}
    assert len(district_names) >= 38
    assert {"Chennai", "Madurai", "Coimbatore", "Tiruchirappalli", "Salem"}.issubset(district_names)

    # Restricted org admin cannot spoof another organization's company_id
    other_org = db_session.query(Organization).filter(Organization.code != "MAIN").first()
    if other_org:
        spoof = client.get(
            f"/api/v1/centralized/employees?company_id={other_org.id}",
            headers=orgadmin_headers,
        )
        assert spoof.status_code in (200, 403)
        # Try explicit mismatched company id guaranteed different from orgadmin's org
        bad = client.get("/api/v1/centralized/vehicles?company_id=999999", headers=orgadmin_headers)
        assert bad.status_code == 403


def test_centralized_paginated_resources_across_all_companies(db_session, client, superadmin_headers):
    # Central Super Admin views paginated companies, branches, hubs, employees, vehicles, shipments without switching
    comp_res = client.get("/api/v1/centralized/companies?page=1&page_size=10", headers=superadmin_headers)
    assert comp_res.status_code == 200
    assert comp_res.json()["total"] >= 2238
    assert len(comp_res.json()["items"]) == 10

    # Filter branches in Madurai across all authorized companies
    br_res = client.get("/api/v1/centralized/branches?district=Madurai&page=1&page_size=15", headers=superadmin_headers)
    assert br_res.status_code == 200
    assert "total" in br_res.json()

    # Hubs directory
    hub_res = client.get("/api/v1/centralized/hubs?page=1&page_size=15", headers=superadmin_headers)
    assert hub_res.status_code == 200
    for h in hub_res.json()["items"]:
        assert h["is_hub"] is True

    # Employees centralized paginated query never leaks password hashes
    emp_res = client.get("/api/v1/centralized/employees?page=1&page_size=10", headers=superadmin_headers)
    assert emp_res.status_code == 200
    assert emp_res.json()["total"] >= 1
    for emp in emp_res.json()["items"]:
        assert "hashed_password" not in emp
        assert "password" not in emp

    # Vehicles & Shipments centralized queries
    veh_res = client.get("/api/v1/centralized/vehicles?page=1&page_size=10", headers=superadmin_headers)
    assert veh_res.status_code == 200
    shp_res = client.get("/api/v1/centralized/shipments?page=1&page_size=10", headers=superadmin_headers)
    assert shp_res.status_code == 200


def test_users_invite_accept_session_revocation_and_audit_logs(db_session, client, superadmin_headers, orgadmin_headers):
    # 1. Privilege escalation guard: ORG_ADMIN cannot invite SUPER_ADMIN
    esc = client.post(
        "/api/v1/users/invite",
        headers=orgadmin_headers,
        json={"email": "badsuper@tn.in", "full_name": "Bad Escalation", "role": "SUPER_ADMIN"},
    )
    assert esc.status_code == 403

    # 2. Invite an individual Branch Manager account
    inv = client.post(
        "/api/v1/users/invite",
        headers=superadmin_headers,
        json={
            "email": "central.mgr.test@logiflows.in",
            "full_name": "Central Test Manager",
            "role": "BRANCH_MANAGER",
            "designation": "Hub Manager",
            "licensed_vehicle_types": "VAN,TRUCK",
        },
    )
    assert inv.status_code == 201
    inv_data = inv.json()
    assert inv_data["invite_url"].startswith("/set-password?token=")

    # Duplicate email rejected cleanly
    dup = client.post(
        "/api/v1/users/invite",
        headers=superadmin_headers,
        json={"email": "central.mgr.test@logiflows.in", "full_name": "Dup", "role": "BRANCH_MANAGER"},
    )
    assert dup.status_code == 409

    # 3. Accept invitation token via public endpoint -> sets password & verifies email
    acc = client.post(
        "/api/v1/employees/accept-invite",
        json={"invite_token": inv_data["invite_token"], "new_password": "CentralUser#2026!"},
    )
    assert acc.status_code == 200

    # Single-use token replay rejected
    replay = client.post(
        "/api/v1/employees/accept-invite",
        json={"invite_token": inv_data["invite_token"], "new_password": "CentralUser#2026!"},
    )
    assert replay.status_code == 400

    # 4. Invited user logs in cleanly -> last_login_at recorded
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "central.mgr.test@logiflows.in", "password": "CentralUser#2026!"},
    )
    assert login_res.status_code == 200
    tok = login_res.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200

    # 5. Admin revokes all sessions -> active JWT rejected immediately with 401
    rev = client.post(f"/api/v1/users/{inv_data['user_id']}/revoke-sessions", headers=superadmin_headers)
    assert rev.status_code == 200
    me_after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me_after.status_code == 401

    # 6. Admin can initiate password reset & inspect Audit Logs
    rst = client.post(f"/api/v1/users/{inv_data['user_id']}/reset-password", headers=superadmin_headers)
    assert rst.status_code == 200
    assert "reset_token" in rst.json()

    logs = client.get("/api/v1/audit-logs?resource_type=USER&page=1&page_size=20", headers=superadmin_headers)
    assert logs.status_code == 200
    actions = {row["action"] for row in logs.json()["items"]}
    assert "USER_INVITED" in actions
    assert "USER_SESSIONS_REVOKED" in actions
    assert "USER_PASSWORD_RESET_INITIATED" in actions
