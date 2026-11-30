"""Comprehensive test suite for Phase 15 Shipday-class features:
- Multi-vehicle VRP fleet auto-assignment
- Stop import with Indian 6-digit PIN code validation
- Continuous telemetry breadcrumbs, rate limiting, and off-route alerts
- Route trail and stream tokens
- Proof of Delivery (POD) submission and parcel completion
- Public tracking live ETA and POD receipt (zero PII)
- B2B API keys and webhooks
"""
import pytest
from datetime import datetime, timezone, timedelta
import json

from app.models.enums import (
    CoordinateSource,
    CoordinateVerificationStatus,
    ParcelStatus,
    PaymentStatus,
    RouteAlertType,
    RouteObjective,
    RouteStatus,
    RouteStopStatus,
    RouteStopType,
    ServiceType,
    StopPriority,
    UserRole,
    VehicleStatus,
    VehicleType,
)
from app.models.organization import Organization
from app.models.branch import Branch
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.proof_of_delivery import ProofOfDelivery
from app.models.telemetry import DriverLocation, RouteAlert
from app.core.security import create_access_token, get_password_hash


def auth_headers(user: User) -> dict:
    token = create_access_token(subject=user.id, role=user.role.value)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def shipday_env(db_session):
    org = db_session.query(Organization).filter(Organization.code == "SHIPDAY_ORG").first()
    if not org:
        org = Organization(name="Shipday India Org", code="SHIPDAY_ORG", contact_email="shipday@logiflows.in", is_active=True)
        db_session.add(org)
        db_session.flush()

    branch = db_session.query(Branch).filter(Branch.branch_code == "BLR01").first()
    if not branch:
        branch = Branch(
            organization_id=org.id,
            branch_name="Bengaluru Central Hub",
            branch_code="BLR01",
            pincode="560001",
            city="Bengaluru",
            state="Karnataka",
            address="100 MG Road",
            contact_email="blr01@logiflows.in",
            contact_phone="9876500001",
            latitude=12.9716,
            longitude=77.5946,
            is_active=True,
        )
        db_session.add(branch)
        db_session.flush()

    mgr = db_session.query(User).filter(User.email == "blrmgr@logiflows.in").first()
    if not mgr:
        mgr = User(
            email="blrmgr@logiflows.in",
            hashed_password=get_password_hash("password123"),
            full_name="Rajesh Kumar",
            role=UserRole.BRANCH_MANAGER,
            organization_id=org.id,
            branch_id=branch.id,
            is_active=True,
        )
        db_session.add(mgr)

    driver1 = db_session.query(User).filter(User.email == "driver1@logiflows.in").first()
    if not driver1:
        driver1 = User(
            email="driver1@logiflows.in",
            hashed_password=get_password_hash("password123"),
            full_name="Suresh Raina",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org.id,
            branch_id=branch.id,
            is_active=True,
        )
        db_session.add(driver1)

    driver2 = db_session.query(User).filter(User.email == "driver2@logiflows.in").first()
    if not driver2:
        driver2 = User(
            email="driver2@logiflows.in",
            hashed_password=get_password_hash("password123"),
            full_name="Amit Patel",
            role=UserRole.DELIVERY_AGENT,
            organization_id=org.id,
            branch_id=branch.id,
            is_active=True,
        )
        db_session.add(driver2)

    v1 = db_session.query(Vehicle).filter(Vehicle.vehicle_number == "KA-01-AB-1234").first()
    if not v1:
        v1 = Vehicle(
            organization_id=org.id,
            branch_id=branch.id,
            vehicle_number="KA-01-AB-1234",
            vehicle_type=VehicleType.BIKE,
            max_weight_kg=50.0,
            status=VehicleStatus.AVAILABLE,
            is_active=True,
        )
        db_session.add(v1)
    else:
        v1.status = VehicleStatus.AVAILABLE

    v2 = db_session.query(Vehicle).filter(Vehicle.vehicle_number == "KA-01-CD-5678").first()
    if not v2:
        v2 = Vehicle(
            organization_id=org.id,
            branch_id=branch.id,
            vehicle_number="KA-01-CD-5678",
            vehicle_type=VehicleType.VAN,
            max_weight_kg=500.0,
            status=VehicleStatus.AVAILABLE,
            is_active=True,
        )
        db_session.add(v2)
    else:
        v2.status = VehicleStatus.AVAILABLE

    # Reset any active dispatches on test routes
    db_session.query(DeliveryRoute).filter(DeliveryRoute.organization_id == org.id).update(
        {DeliveryRoute.is_active_dispatch: False, DeliveryRoute.status: RouteStatus.COMPLETED}
    )
    db_session.commit()

    return {
        "org": org,
        "branch": branch,
        "manager": mgr,
        "driver1": driver1,
        "driver2": driver2,
        "v1": v1,
        "v2": v2,
    }


def create_sample_parcel(db, org, branch, tn="LOGI-TEST-001", weight=5.0, status=ParcelStatus.AT_DESTINATION_BRANCH):
    parcel = db.query(Parcel).filter(Parcel.tracking_number == tn).first()
    if not parcel:
        parcel = Parcel(
            origin_branch_id=branch.id,
            dest_branch_id=branch.id,
            tracking_number=tn,
            sender_name="Sender Co",
            sender_phone="9876543210",
            sender_address="Indiranagar 100ft Road",
            sender_city="Bengaluru",
            sender_state="Karnataka",
            sender_pincode="560038",
            origin_latitude=12.9783,
            origin_longitude=77.6408,
            origin_coordinate_source=CoordinateSource.VERIFIED_GEOCODING,
            origin_confidence=0.95,
            origin_verification_status=CoordinateVerificationStatus.VERIFIED,
            receiver_name="Kavita Rao",
            receiver_phone="9123456780",
            receiver_address="Koramangala 4th Block",
            receiver_city="Bengaluru",
            receiver_state="Karnataka",
            receiver_pincode="560034",
            dest_latitude=12.9352,
            dest_longitude=77.6245,
            dest_coordinate_source=CoordinateSource.VERIFIED_GEOCODING,
            dest_confidence=0.92,
            dest_verification_status=CoordinateVerificationStatus.VERIFIED,
            weight_kg=weight,
            length_cm=20.0,
            width_cm=15.0,
            height_cm=10.0,
            volumetric_weight_kg=0.6,
            service_type=ServiceType.EXPRESS,
            delivery_status=status,
            payment_status=PaymentStatus.PAID,
            base_charge=100.0,
            total_charge=118.0,
            current_location=branch.branch_name,
        )
        db.add(parcel)
        db.commit()
        db.refresh(parcel)
    return parcel


class TestShipdayPhase15:
    """Shipday-class capabilities verification test suite."""

    def test_import_template_and_stop_import(self, client, shipday_env, db_session):
        mgr = shipday_env["manager"]
        branch = shipday_env["branch"]

        # 1. Download template
        res = client.get("/api/v1/routes/import-template", headers=auth_headers(mgr))
        assert res.status_code == 200
        assert "location_name,address,pincode" in res.text

        # 2. Import stops with valid and invalid PIN codes
        payload = {
            "branch_id": branch.id,
            "stops_data": [
                {
                    "location_name": "Tech Park Delivery",
                    "address": "Whitefield Main Rd",
                    "pincode": "560066",
                    "latitude": 12.9698,
                    "longitude": 77.7499,
                    "priority": "HIGH",
                    "service_minutes": 8.0,
                },
                {
                    "location_name": "JP Nagar Stop",
                    "address": "JP Nagar 2nd Phase",
                    "pincode": "999",  # Invalid 3-digit PIN
                    "latitude": 12.9063,
                    "longitude": 77.5857,
                    "priority": "NORMAL",
                    "service_minutes": 5.0,
                },
            ],
        }
        res_import = client.post("/api/v1/routes/import-stops", json=payload, headers=auth_headers(mgr))
        assert res_import.status_code == 200
        data = res_import.json()
        assert len(data["imported_stops"]) == 2
        assert any("Invalid Indian PIN" in w for w in data["warnings"])
        assert data["imported_stops"][0]["priority"] == "HIGH"
        assert data["imported_stops"][0]["service_minutes"] == 8.0

    def test_auto_assign_multi_vehicle(self, client, shipday_env, db_session):
        mgr = shipday_env["manager"]
        org = shipday_env["org"]
        branch = shipday_env["branch"]

        p1 = create_sample_parcel(db_session, org, branch, tn="LOGI-AUTO-001", weight=10.0)
        p2 = create_sample_parcel(db_session, org, branch, tn="LOGI-AUTO-002", weight=15.0)

        req = {
            "branch_id": branch.id,
            "parcel_ids": [p1.id, p2.id],
            "vehicle_ids": [shipday_env["v1"].id, shipday_env["v2"].id],
            "objective": "FASTEST",
            "return_to_hub": True,
            "time_limit_seconds": 2.0,
        }
        res = client.post("/api/v1/routes/auto-assign", json=req, headers=auth_headers(mgr))
        assert res.status_code == 200
        data = res.json()
        assert data["branch_id"] == branch.id
        assert data["total_parcels_assigned"] >= 1
        assert len(data["routes_created"]) >= 1

    def test_telemetry_breadcrumbs_rate_limiting_and_alerts(self, client, shipday_env, db_session):
        mgr = shipday_env["manager"]
        driver1 = shipday_env["driver1"]
        org = shipday_env["org"]
        branch = shipday_env["branch"]

        p = create_sample_parcel(db_session, org, branch, tn="LOGI-TEL-001", weight=5.0)

        # Create a route and dispatch it
        create_req = {
            "branch_id": branch.id,
            "vehicle_id": shipday_env["v1"].id,
            "driver_id": driver1.id,
            "parcel_ids": [p.id],
            "objective": "FASTEST",
            "return_to_hub": True,
        }
        res_create = client.post("/api/v1/routes", json=create_req, headers=auth_headers(mgr))
        assert res_create.status_code == 201
        r_id = res_create.json()["id"]

        # Dispatch route
        res_disp = client.post(f"/api/v1/routes/{r_id}/dispatch", json={"driver_id": driver1.id, "vehicle_id": shipday_env["v1"].id}, headers=auth_headers(mgr))
        assert res_disp.status_code == 200

        # Start route
        res_start = client.post(f"/api/v1/routes/{r_id}/start", headers=auth_headers(driver1))
        assert res_start.status_code == 200

        # Ingest first ping
        now_iso = datetime.now(timezone.utc).isoformat()
        ping1 = {
            "latitude": 12.9720,
            "longitude": 77.5950,
            "speed_kmh": 35.0,
            "heading_deg": 90.0,
            "accuracy_m": 5.0,
            "timestamp": now_iso,
        }
        res_ping1 = client.post(f"/api/v1/routes/{r_id}/telemetry", json=ping1, headers=auth_headers(driver1))
        assert res_ping1.status_code == 200
        data_p1 = res_ping1.json()
        assert data_p1["route_id"] == r_id
        assert data_p1["freshness_seconds"] <= 10.0

        # Rapid fire ping (< 1s delta) triggers rate limit 429
        res_flood = client.post(f"/api/v1/routes/{r_id}/telemetry", json=ping1, headers=auth_headers(driver1))
        assert res_flood.status_code == 429
        assert "rate limit" in res_flood.json()["detail"].lower()

        # Wait for rate limit window to expire (> 1.0s)
        import time
        time.sleep(1.1)

        # Send off-route ping (far away coordinate: Delhi instead of Bengaluru)
        ping_off = {
            "latitude": 28.6139,
            "longitude": 77.2090,
            "speed_kmh": 40.0,
            "heading_deg": 180.0,
            "timestamp": (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat(),
        }
        res_off = client.post(f"/api/v1/routes/{r_id}/telemetry", json=ping_off, headers=auth_headers(driver1))
        assert res_off.status_code == 200

        # Verify trail
        res_trail = client.get(f"/api/v1/routes/{r_id}/trail", headers=auth_headers(mgr))
        assert res_trail.status_code == 200
        trail = res_trail.json()
        assert trail["total_points"] >= 2

        # Verify alerts generated (OFF_ROUTE alert)
        res_alerts = client.get(f"/api/v1/routes/{r_id}/alerts", headers=auth_headers(mgr))
        assert res_alerts.status_code == 200
        alerts = res_alerts.json()
        assert any(a["alert_type"] == "OFF_ROUTE" for a in alerts)

        # Resolve the alert
        off_a = next(a for a in alerts if a["alert_type"] == "OFF_ROUTE")
        res_res = client.post(f"/api/v1/routes/alerts/{off_a['id']}/resolve", headers=auth_headers(mgr))
        assert res_res.status_code == 200
        assert res_res.json()["is_resolved"] is True

        # Generate stream token
        res_tok = client.post("/api/v1/routes/stream-token", headers=auth_headers(mgr))
        assert res_tok.status_code == 200
        st = res_tok.json()
        assert st["token"].startswith("st_")
        assert "live/fleet" in st["stream_url"]

    def test_proof_of_delivery_and_public_tracking(self, client, shipday_env, db_session):
        mgr = shipday_env["manager"]
        driver1 = shipday_env["driver1"]
        org = shipday_env["org"]
        branch = shipday_env["branch"]

        p = create_sample_parcel(db_session, org, branch, tn="LOGI-POD-001", weight=3.5)

        # Plan and dispatch
        res_c = client.post(
            "/api/v1/routes",
            json={
                "branch_id": branch.id,
                "vehicle_id": shipday_env["v1"].id,
                "driver_id": driver1.id,
                "parcel_ids": [p.id],
                "objective": "FASTEST",
            },
            headers=auth_headers(mgr),
        )
        r_id = res_c.json()["id"]
        res_disp = client.post(f"/api/v1/routes/{r_id}/dispatch", json={"driver_id": driver1.id, "vehicle_id": shipday_env["v1"].id}, headers=auth_headers(mgr))
        assert res_disp.status_code == 200
        res_start = client.post(f"/api/v1/routes/{r_id}/start", headers=auth_headers(driver1))
        assert res_start.status_code == 200

        # Check public tracking while OUT_FOR_DELIVERY
        res_track1 = client.get(f"/api/v1/tracking/public/{p.tracking_number}")
        assert res_track1.status_code == 200
        track1 = res_track1.json()
        assert track1["status"] == "OUT_FOR_DELIVERY"
        assert track1["driver_first_name"] == "Suresh"  # Only first name, no PII
        assert track1["vehicle_type"] == "BIKE"
        assert track1["stops_away"] == 0

        # Submit Proof of Delivery
        stop_id = res_c.json()["stops"][0]["id"]
        pod_req = {
            "recipient_name": "Kavita Rao",
            "signature_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=",
            "photo_url": "https://cdn.logiflows.in/pod/p001.jpg",
            "notes": "Handed over to security desk with gate pass",
            "latitude": 12.9352,
            "longitude": 77.6245,
            "otp": "4592",
        }
        res_pod = client.post(f"/api/v1/routes/{r_id}/stops/{stop_id}/pod", json=pod_req, headers=auth_headers(driver1))
        assert res_pod.status_code == 200
        pod_data = res_pod.json()
        assert pod_data["recipient_name"] == "Kavita Rao"
        assert pod_data["otp_verified"] is True

        # Verify stop POD retrieval
        res_get_pod = client.get(f"/api/v1/routes/{r_id}/stops/{stop_id}/pod", headers=auth_headers(driver1))
        assert res_get_pod.status_code == 200

        # Public tracking after delivery displays POD receipt without phone/address PII
        res_track2 = client.get(f"/api/v1/tracking/public/{p.tracking_number}")
        assert res_track2.status_code == 200
        track2 = res_track2.json()
        assert track2["status"] == "DELIVERED"
        assert track2["pod_recipient_name"] == "Kavita Rao"
        assert track2["pod_signature_url"] is not None

    def test_b2b_api_keys_and_webhooks(self, client, shipday_env, db_session):
        # Create an Org Admin
        org = shipday_env["org"]
        org_admin = db_session.query(User).filter(User.email == "orgadmin@logiflows.in").first()
        if not org_admin:
            org_admin = User(
                email="orgadmin@logiflows.in",
                hashed_password=get_password_hash("password123"),
                full_name="Admin User",
                role=UserRole.ORG_ADMIN,
                organization_id=org.id,
                is_active=True,
            )
            db_session.add(org_admin)
            db_session.commit()

        # 1. Create API key
        key_res = client.post(
            "/api/v1/api-keys",
            json={"name": "ERP Integration Key", "expires_in_days": 90},
            headers=auth_headers(org_admin),
        )
        assert key_res.status_code == 201
        key_data = key_res.json()
        assert key_data["key_prefix"].startswith("lf_")
        assert key_data["api_key"].startswith("lf_")
        k_id = key_data["id"]

        # List keys
        list_res = client.get("/api/v1/api-keys", headers=auth_headers(org_admin))
        assert list_res.status_code == 200
        assert any(k["id"] == k_id for k in list_res.json())

        # Revoke key
        del_res = client.delete(f"/api/v1/api-keys/{k_id}", headers=auth_headers(org_admin))
        assert del_res.status_code == 204

        # 2. Register Webhook
        wh_res = client.post(
            "/api/v1/webhooks",
            json={
                "url": "https://api.partner.in/webhooks/logiflows",
                "event_types": ["DELIVERY_COMPLETED", "ROUTE_DELAYED"],
            },
            headers=auth_headers(org_admin),
        )
        assert wh_res.status_code == 201
        wh_data = wh_res.json()
        wh_id = wh_data["id"]

        # List webhooks
        wh_list = client.get("/api/v1/webhooks", headers=auth_headers(org_admin))
        assert wh_list.status_code == 200
        assert any(w["id"] == wh_id for w in wh_list.json())

        # Delete webhook
        wh_del = client.delete(f"/api/v1/webhooks/{wh_id}", headers=auth_headers(org_admin))
        assert wh_del.status_code == 204
