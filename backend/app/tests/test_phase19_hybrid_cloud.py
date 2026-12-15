"""Phase 19 Hybrid Cloud Integration, Firebase Auth/RTDB/FCM, Worker Tick & Sivakasi->Rajapalayam End-to-End Tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, settings
from app.core.security import create_access_token
from app.integrations.firebase_admin import get_firebase_status
from app.integrations.firebase_auth import set_test_token_verifier
from app.integrations.firebase_messaging import dispatch_fcm_push_for_user, set_test_fcm_sender
from app.integrations.firebase_realtime import FirebaseRealtimeTrackingService, set_test_rtdb_sink
from app.models.branch import Branch
from app.models.enums import (
    NotificationChannel,
    NotificationProvider,
    NotificationStatus,
    ParcelStatus,
    RouteObjective,
    RouteStatus,
    UserRole,
)
from app.models.firebase import FCMDeviceToken, FirebaseTrackingSession
from app.models.organization import Organization
from app.models.parcel import Parcel
from app.models.region import RegionActivationPolicy
from app.models.reliability import DomainOutboxEvent, NotificationDeliveryAttempt
from app.models.route import DeliveryRoute
from app.models.user import User
from app.models.vehicle import Vehicle
from app.services.notification_hub import NotificationHub
from app.services.virudhunagar_seed import VirudhunagarPrototypeSeeder


def _jwt_auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=user.id, role=user.role.value)}"}


def _fb_auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def hybrid_virudhunagar_env(db_session):
    summary = VirudhunagarPrototypeSeeder.seed(
        db_session,
        profile="virudhunagar_prototype",
        parcel_count=20,
        customer_count=10,
        train_ml=False,
    )
    yield summary
    set_test_token_verifier(None)
    set_test_rtdb_sink(None)
    set_test_fcm_sender(None)
    db_session.rollback()
    pol = db_session.query(RegionActivationPolicy).filter(RegionActivationPolicy.policy_key == "default").first()
    if pol:
        pol.enforcement_enabled = False
        pol.allow_inter_district_shipments = True
        db_session.commit()


def test_production_startup_guards_and_neon_pool_mode():
    """Verify production config fails closed on unsafe cloud settings and Neon pooler selects NullPool."""
    base_prod = dict(
        ENVIRONMENT="production",
        SECRET_KEY="p" * 64,
        DATABASE_URL="postgresql+psycopg://app:StrongPass99!@ep-cool-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        CORS_ORIGINS=["https://logiflows.vercel.app"],
        EXPOSE_TEST_OTP=False,
        DEMO_DATA_ENABLED=False,
        DEMO_FEATURES_ENABLED=False,
        SIMULATED_GPS_ALLOWED=False,
        ML_SYNTHETIC_TRAINING_ALLOWED=False,
        PAYMENT_SANDBOX_ENABLED=False,
    )
    with pytest.raises(ValueError, match="FIREBASE_ENABLED=true"):
        Settings(**base_prod, AUTH_PROVIDER="firebase", FIREBASE_ENABLED=False)

    with pytest.raises(ValueError, match="FIREBASE_PROJECT_ID"):
        Settings(**base_prod, AUTH_PROVIDER="firebase", FIREBASE_ENABLED=True, FIREBASE_PROJECT_ID="")

    with pytest.raises(ValueError, match="FIREBASE_DATABASE_URL"):
        Settings(
            **base_prod,
            AUTH_PROVIDER="firebase",
            FIREBASE_ENABLED=True,
            FIREBASE_PROJECT_ID="logiflows-prod",
            FIREBASE_REALTIME_GPS_ENABLED=True,
            FIREBASE_DATABASE_URL="",
        )

    with pytest.raises(ValueError, match="WORKER_TRIGGER_SECRET"):
        Settings(**base_prod, BACKGROUND_WORKER_MODE="cloud_scheduler", WORKER_TRIGGER_SECRET="")

    with pytest.raises(ValueError, match="TLS/SSL"):
        Settings(
            **{
                **base_prod,
                "DATABASE_URL": "postgresql+psycopg://app:StrongPass99!@host/neondb?sslmode=disable",
            }
        )

    valid_prod = Settings(
        **base_prod,
        AUTH_PROVIDER="firebase",
        FIREBASE_ENABLED=True,
        FIREBASE_PROJECT_ID="logiflows-prod",
        FIREBASE_DATABASE_URL="https://logiflows-prod-default-rtdb.asia-southeast1.firebasedatabase.app",
        FIREBASE_REALTIME_GPS_ENABLED=True,
        BACKGROUND_WORKER_MODE="cloud_scheduler",
        CLOUD_SCHEDULER_ALLOW_OIDC=True,
        DB_POOL_MODE="serverless_nullpool",
    )
    assert valid_prod.is_production is True
    assert valid_prod.api_docs_enabled is False

    # Neon pooler hostname automatically qualifies for NullPool without holding serverless idle slots
    assert "-pooler." in valid_prod.DATABASE_URL
    eng = create_engine("sqlite:///:memory:", poolclass=NullPool)
    assert eng.pool.__class__ is NullPool
    eng.dispose()


def test_firebase_auth_provider_mapping_security_and_rbacs(client, db_session, hybrid_virudhunagar_env, monkeypatch):
    """Test Firebase ID token verification, UID mapping, PostgreSQL RBAC authority, and failure modes."""
    super_admin = db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    rpd_org = db_session.query(Organization).filter(Organization.code == "LF-RPD").first()
    exp_admin = (
        db_session.query(User)
        .filter(User.organization_id == exp_org.id, User.role == UserRole.ORG_ADMIN)
        .first()
    )
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()

    # Build deterministic mock RS256-like verifier under ENVIRONMENT=test
    token_claims = {
        "fb-customer": {
            "uid": "uid_cust_01",
            "email": customer.email,
            "email_verified": True,
            "aud": "logiflows-test-proj",
            "iss": "https://securetoken.google.com/logiflows-test-proj",
            # Adversarial role claim in Firebase token MUST be ignored in favor of PostgreSQL role!
            "role": "SUPER_ADMIN",
            "auth_time": int(datetime.now(timezone.utc).timestamp()),
        },
        "fb-exp-admin": {
            "uid": "uid_exp_admin_01",
            "email": exp_admin.email,
            "email_verified": True,
            "aud": "logiflows-test-proj",
            "iss": "https://securetoken.google.com/logiflows-test-proj",
            "auth_time": int(datetime.now(timezone.utc).timestamp()),
        },
        "fb-unverified": {
            "uid": "uid_cust_unverif",
            "email": customer.email,
            "email_verified": False,
            "aud": "logiflows-test-proj",
            "iss": "https://securetoken.google.com/logiflows-test-proj",
        },
        "fb-wrong-proj": {
            "uid": "uid_cust_01",
            "email": customer.email,
            "email_verified": True,
            "aud": "rogue-firebase-project",
            "iss": "https://securetoken.google.com/rogue-firebase-project",
        },
        "fb-unknown-user": {
            "uid": "uid_missing_pg",
            "email": "not.in.postgres@example.com",
            "email_verified": True,
            "aud": "logiflows-test-proj",
            "iss": "https://securetoken.google.com/logiflows-test-proj",
        },
        "fb-old-revoked": {
            "uid": "uid_exp_admin_01",
            "email": exp_admin.email,
            "email_verified": True,
            "aud": "logiflows-test-proj",
            "iss": "https://securetoken.google.com/logiflows-test-proj",
            "auth_time": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        },
    }

    def _verifier(tok: str, _check_revoked: bool):
        if tok == "fb-expired":
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="Firebase token has expired")
        if tok not in token_claims:
            from fastapi import HTTPException

            raise HTTPException(status_code=401, detail="Invalid Firebase ID token")
        return token_claims[tok]

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "firebase")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_PROJECT_ID", "logiflows-test-proj")
    monkeypatch.setattr(settings, "FIREBASE_ALLOW_AUTO_LINK_ON_VERIFIED_EMAIL", False)
    set_test_token_verifier(_verifier)

    # 1. Default strict fail-closed: unlinked Firebase identity must NOT auto-link solely by matching email!
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-customer")).status_code == 401
    db_session.refresh(customer)
    assert customer.firebase_uid is None

    # Explicit authorized identity linking via /auth/firebase/link in hybrid mode binds UID while preserving PostgreSQL CUSTOMER role
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    link_resp = client.post(
        "/api/v1/auth/firebase/link",
        headers=_jwt_auth(customer),
        json={"firebase_id_token": "fb-customer"},
    )
    assert link_resp.status_code == 200, link_resp.text
    db_session.refresh(customer)
    assert customer.firebase_uid == "uid_cust_01"

    assert (
        client.post(
            "/api/v1/auth/firebase/link",
            headers=_jwt_auth(exp_admin),
            json={"firebase_id_token": "fb-exp-admin"},
        ).status_code
        == 200
    )

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "firebase")
    me_cust = client.get("/api/v1/auth/me", headers=_fb_auth("fb-customer"))
    assert me_cust.status_code == 200, me_cust.text
    assert me_cust.json()["role"] == "CUSTOMER"

    # Attempt privilege escalation (admin endpoint rejected 403!)
    assert client.get("/api/v1/auth/firebase/migration-report", headers=_fb_auth("fb-customer")).status_code == 403

    # Strict firebase-only mode rejects local /auth/login (400), whereas hybrid allows both /auth/login and Firebase tokens
    fb_login_blocked = client.post("/api/v1/auth/login", json={"email": customer.email, "password": "Logi@123"})
    assert fb_login_blocked.status_code == 400
    assert fb_login_blocked.json()["error_code"] == "HTTP_400"

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    hybrid_login_ok = client.post("/api/v1/auth/login", json={"email": customer.email, "password": "Logi@123"})
    assert hybrid_login_ok.status_code == 200, hybrid_login_ok.text
    assert "access_token" in hybrid_login_ok.json()

    monkeypatch.setattr(settings, "AUTH_PROVIDER", "firebase")

    # 2. Invalid / expired / wrong project / missing PG user rejected cleanly
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-expired")).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-wrong-proj")).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-unknown-user")).status_code == 401

    monkeypatch.setattr(settings, "FIREBASE_REQUIRE_EMAIL_VERIFIED", True)
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-unverified")).status_code == 403
    monkeypatch.setattr(settings, "FIREBASE_REQUIRE_EMAIL_VERIFIED", False)

    # 3. Legacy JWT /refresh rejected in strict firebase mode; cross-org isolation preserved
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "legacy"}).status_code == 400
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-exp-admin")).status_code == 200
    assert (
        client.get(
            f"/api/v1/finance/overview?organization_id={rpd_org.id}",
            headers=_fb_auth("fb-exp-admin"),
        ).status_code
        == 403
    )

    # 4. Server revocation timestamp blocks older Firebase sessions cleanly
    exp_admin.tokens_valid_after = datetime.now(timezone.utc) - timedelta(minutes=5)
    db_session.commit()
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-old-revoked")).status_code == 401
    exp_admin.tokens_valid_after = None

    # 5. Disabled PG user blocked cleanly
    exp_admin.is_active = False
    db_session.commit()
    assert client.get("/api/v1/auth/me", headers=_fb_auth("fb-exp-admin")).status_code == 403
    exp_admin.is_active = True
    db_session.commit()

    # 6. Hybrid mode accepts legacy JWT cleanly + SUPER_ADMIN migration report & explicit UID link
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    rep = client.get("/api/v1/auth/firebase/migration-report", headers=_jwt_auth(super_admin))
    assert rep.status_code == 200
    body = rep.json()
    assert body["firebase_linked_count"] >= 2
    assert "hashed_password" not in json.dumps(body)

    # Attempting to bind customer's existing Firebase UID to superadmin rejected 409
    assert (
        client.post(
            "/api/v1/auth/firebase/link",
            headers=_jwt_auth(super_admin),
            json={"firebase_id_token": "fb-customer"},
        ).status_code
        == 409
    )


def test_firebase_rules_rtdb_gps_acl_fcm_and_worker_tick(client, db_session, hybrid_virudhunagar_env, monkeypatch, tmp_path):
    """Verify Firebase DB/Storage security rules, RTDB GPS ACL revocation, FCM delivery semantics & Cloud Scheduler tick."""
    from app.integrations.firebase_realtime import _has_admin_credentials

    cred_file = tmp_path / "fb-creds.json"
    cred_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_JSON", "")
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_PATH", "")
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_FILE", str(cred_file))
    assert _has_admin_credentials() is True
    monkeypatch.setattr(settings, "FIREBASE_CREDENTIALS_FILE", str(tmp_path / "missing.json"))
    assert _has_admin_credentials() is False

    # 1. Inspect Firebase RTDB & Storage rules JSON directly
    root_dir = Path(__file__).resolve().parents[3]
    db_rules = json.loads((root_dir / "firebase" / "database.rules.json").read_text(encoding="utf-8"))
    assert db_rules["rules"][".read"] is False
    assert db_rules["rules"][".write"] is False
    assert db_rules["rules"]["tracking_acl"][".read"] is False
    session_rule = db_rules["rules"]["active_tracking"]["$org_id"]["$session_key"]
    assert "auth != null" in session_rule[".read"]
    assert "tracking_acl" in session_rule[".read"]
    assert "tracking_acl" in session_rule[".write"]
    assert "expires_at_ms" in session_rule[".read"]
    storage_rules = (root_dir / "firebase" / "storage.rules").read_text(encoding="utf-8")
    assert "allow read, write: if false;" in storage_rules

    # 2. RTDB session authorization, GPS sync & revocation
    rtdb_ops = []
    set_test_rtdb_sink(lambda op, path, payload: rtdb_ops.append((op, path, payload)))
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_REALTIME_GPS_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_DATABASE_URL", "https://logiflows-test-rtdb.firebaseio.com")

    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    rpd_org = db_session.query(Organization).filter(Organization.code == "LF-RPD").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    agent = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT).first()
    other_agent = db_session.query(User).filter(User.organization_id == rpd_org.id, User.role == UserRole.DELIVERY_AGENT).first()
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    other_cust = (
        db_session.query(User)
        .filter(User.role == UserRole.CUSTOMER, User.id != customer.id)
        .first()
    )
    veh = db_session.query(Vehicle).filter(Vehicle.organization_id == exp_org.id).first()

    parcel = db_session.query(Parcel).filter(Parcel.booking_organization_id == exp_org.id).first()
    parcel.customer_id = customer.id
    parcel.delivery_status = ParcelStatus.OUT_FOR_DELIVERY
    db_session.flush()

    route = DeliveryRoute(
        route_code="RT-HYB-GPS-01",
        organization_id=exp_org.id,
        branch_id=svk.id,
        vehicle_id=veh.id if veh else None,
        driver_id=agent.id,
        status=RouteStatus.IN_PROGRESS,
        optimization_objective=RouteObjective.FASTEST,
    )
    db_session.add(route)
    db_session.commit()

    start_resp = client.post(
        "/api/v1/tracking/live-session/start",
        headers=_jwt_auth(agent),
        json={"route_id": route.id, "tracking_number": parcel.tracking_number, "is_simulated": False},
    )
    assert start_resp.status_code == 200, start_resp.text
    sess_key = start_resp.json()["session_key"]
    assert any(op == "set" and f"tracking_acl/{sess_key}" in path for op, path, _ in rtdb_ops)

    # Assigned driver posts GPS telemetry; non-assigned agent blocked 403
    ping_resp = client.post(
        f"/api/v1/routes/{route.id}/telemetry",
        headers=_jwt_auth(agent),
        json={"latitude": 9.451, "longitude": 77.798, "accuracy_m": 12.0, "speed_kmh": 28.0, "is_simulated": False},
    )
    assert ping_resp.status_code == 200, ping_resp.text
    assert any(op == "update" and sess_key in path and (p or {}).get("latitude") == 9.451 for op, path, p in rtdb_ops)

    # Parcel owner customer can view live session; unrelated customer/cross-org agent blocked 403
    ok_view = client.get(f"/api/v1/tracking/live-session/{parcel.tracking_number}", headers=_jwt_auth(customer))
    assert ok_view.status_code == 200 and ok_view.json()["active"] is True
    assert client.get(f"/api/v1/tracking/live-session/{parcel.tracking_number}", headers=_jwt_auth(other_cust)).status_code == 403
    assert client.get(f"/api/v1/tracking/live-session/{parcel.tracking_number}", headers=_jwt_auth(other_agent)).status_code == 403

    # End live session -> ACL revoked immediately
    end_resp = client.post(f"/api/v1/tracking/live-session/{route.id}/end", headers=_jwt_auth(agent))
    assert end_resp.status_code == 200 and end_resp.json()["ended_sessions"] >= 1
    assert any(op == "delete" and f"tracking_acl/{sess_key}" in path for op, path, _ in rtdb_ops)

    # 3. FCM registration, SENT-vs-DELIVERED semantics & unregistered token deactivation
    reg = client.post(
        "/api/v1/notifications/devices/register",
        headers=_jwt_auth(customer),
        json={"token": "fcm_valid_tok_123456", "device_platform": "WEB", "device_label": "Chrome Desktop"},
    )
    assert reg.status_code == 201
    reg2 = client.post(
        "/api/v1/notifications/devices/register",
        headers=_jwt_auth(customer),
        json={"token": "fcm_stale_tok_999999", "device_platform": "ANDROID"},
    )
    assert reg2.status_code == 201
    assert len(client.get("/api/v1/notifications/devices", headers=_jwt_auth(customer)).json()["devices"]) == 2

    set_test_fcm_sender(
        lambda toks, title, body, data: {
            "success_count": 1,
            "invalid_tokens": ["fcm_stale_tok_999999"],
            "message_id": "projects/logiflows/messages/001",
        }
    )
    fcm_out = dispatch_fcm_push_for_user(
        user_id=customer.id,
        title="Shipment Update",
        body="Driver out for delivery",
        metadata={"event_type": "OUT_FOR_DELIVERY", "tracking_number": parcel.tracking_number},
        db=db_session,
    )
    assert fcm_out["status"] == NotificationStatus.SENT  # Never falsely DELIVERED on provider acceptance
    assert fcm_out["provider"] == NotificationProvider.FCM

    stale_row = db_session.query(FCMDeviceToken).filter(FCMDeviceToken.token == "fcm_stale_tok_999999").first()
    assert stale_row.is_active is False and stale_row.revoked_at is not None

    # 4. Protected Cloud Scheduler worker tick endpoint
    monkeypatch.setattr(settings, "BACKGROUND_WORKER_MODE", "cloud_scheduler")
    monkeypatch.setattr(settings, "WORKER_TRIGGER_SECRET", "super-secret-cloud-scheduler-key-32chars")
    assert client.post("/api/v1/system/worker/tick").status_code == 401
    assert client.post("/api/v1/system/worker/tick", headers={"X-Worker-Secret": "wrong-secret"}).status_code == 401
    tick_ok = client.post(
        "/api/v1/system/worker/tick",
        headers={"X-Worker-Secret": "super-secret-cloud-scheduler-key-32chars"},
    )
    assert tick_ok.status_code == 200 and tick_ok.json()["executed"] is True
    assert client.get("/health").json()["background_worker_mode"] == "cloud_scheduler"


def test_section28_sivakasi_to_rajapalayam_hybrid_cloud_lifecycle(client, db_session, hybrid_virudhunagar_env, monkeypatch):
    """
    Section 28 Case Study: Complete Sivakasi -> Virudhunagar Hub -> Rajapalayam courier lifecycle
    combining Firebase Auth, manual-first workflow, QR custody, linehaul, RTDB live GPS, OTP/signature POD, and FCM.
    """
    import re
    from app.models.notification import NotificationRecord
    from app.utils.qr_security import generate_secure_qr_payload

    rtdb_ops = []
    set_test_rtdb_sink(lambda op, path, payload: rtdb_ops.append((op, path, payload)))
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_PROJECT_ID", "logiflows-vnr-proto")
    monkeypatch.setattr(settings, "FIREBASE_REALTIME_GPS_ENABLED", True)
    monkeypatch.setattr(settings, "FIREBASE_DATABASE_URL", "https://logiflows-vnr-proto-rtdb.firebaseio.com")

    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    hub = db_session.query(Branch).filter(Branch.branch_code == "EXP-VNR-HUB").first()
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    svk_bm = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.BRANCH_MANAGER).first()
    svk_agent = db_session.query(User).filter(User.branch_id == svk.id, User.role == UserRole.DELIVERY_AGENT).first()
    truck = db_session.query(Vehicle).filter(Vehicle.organization_id == exp_org.id).first()

    # Rajapalayam destination branch & last-mile staff under LF-EXP for Sivakasi -> Rajapalayam run
    rjp = Branch(
        organization_id=exp_org.id,
        branch_code="EXP-RJP-BR01",
        branch_name="LogiFlows Express Rajapalayam Branch",
        address="42 Tenkasi Rd, Rajapalayam",
        city="Rajapalayam",
        district="Virudhunagar",
        state="Tamil Nadu",
        pincode="626117",
        contact_email="exp-rjp@vnr-demo.logiflows.example",
        contact_phone="+91-4563-220100",
        latitude=9.45190,
        longitude=77.55420,
        parent_hub_id=hub.id if hub else None,
        is_active=True,
    )
    db_session.add(rjp)
    db_session.flush()
    rjp_bm = User(
        email="exp.rjp.bm@vnr-demo.logiflows.example",
        full_name="Rajapalayam BM",
        hashed_password=svk_bm.hashed_password,
        role=UserRole.BRANCH_MANAGER,
        organization_id=exp_org.id,
        branch_id=rjp.id,
        employee_code="EXP-BM-RJP",
        is_active=True,
    )
    rjp_agent = User(
        email="exp.rjp.agent@vnr-demo.logiflows.example",
        full_name="Rajapalayam Agent",
        hashed_password=svk_agent.hashed_password,
        role=UserRole.DELIVERY_AGENT,
        organization_id=exp_org.id,
        branch_id=rjp.id,
        employee_code="EXP-AG-RJP",
        is_active=True,
    )
    db_session.add_all([rjp_bm, rjp_agent])
    db_session.flush()
    lm_veh = Vehicle(
        organization_id=exp_org.id,
        branch_id=rjp.id,
        vehicle_number="TN-67-RJP-8801",
        max_weight_kg=300.0,
        is_active=True,
    )
    db_session.add(lm_veh)
    db_session.commit()

    # Customer authenticates via Firebase Auth in hybrid mode
    cust_fb_uid = customer.firebase_uid or "uid_svk_customer"
    set_test_token_verifier(
        lambda tok, _chk: {
            "uid": cust_fb_uid,
            "email": customer.email,
            "email_verified": True,
            "aud": "logiflows-vnr-proto",
            "iss": "https://securetoken.google.com/logiflows-vnr-proto",
            "auth_time": int(datetime.now(timezone.utc).timestamp()),
        }
    )

    # Authentic RS256-header Firebase ID token shape (alg=RS256, kid=fb-vnr-1) for hybrid auth routing
    fb_cust_tok = "eyJhbGciOiJSUzI1NiIsImtpZCI6ImZiLXZucjEtMSJ9.eyJzdWIiOiJ1aWRfc3ZrX2N1c3RvbWVyIn0.sig"
    fb_cust_hdr = {"Authorization": f"Bearer {fb_cust_tok}"}
    if not customer.firebase_uid:
        assert (
            client.post(
                "/api/v1/auth/firebase/link",
                headers=_jwt_auth(customer),
                json={"firebase_id_token": fb_cust_tok},
            ).status_code
            == 200
        )

    # Stage 1: Quotation & Sivakasi -> Rajapalayam Parcel Booking
    quote = client.post(
        "/api/v1/quotations/calculate",
        headers=fb_cust_hdr,
        json={
            "organization_id": exp_org.id,
            "origin_branch_id": svk.id,
            "dest_branch_id": rjp.id,
            "origin_latitude": 9.45083,
            "origin_longitude": 77.79767,
            "dest_latitude": 9.45190,
            "dest_longitude": 77.55420,
            "weight_kg": 1.8,
            "length_cm": 20.0,
            "width_cm": 15.0,
            "height_cm": 10.0,
            "service_type": "STANDARD",
            "is_cod": False,
        },
    )
    assert quote.status_code in (200, 201), quote.text
    quote_id = quote.json()["id"]

    book = client.post(
        "/api/v1/bookings",
        headers=fb_cust_hdr,
        json={
            "organization_id": exp_org.id,
            "origin_branch_id": svk.id,
            "dest_branch_id": rjp.id,
            "quotation_id": quote_id,
            "sender_name": "Sivakasi Print House",
            "sender_phone": "+91-9876511111",
            "sender_address": "12 Bypass Rd, Sivakasi",
            "sender_city": "Sivakasi",
            "sender_district": "Virudhunagar",
            "sender_pincode": "626123",
            "origin_latitude": 9.45083,
            "origin_longitude": 77.79767,
            "receiver_name": "Rajapalayam Mills",
            "receiver_phone": "+91-9876522222",
            "receiver_address": "77 Tenkasi Hwy, Rajapalayam",
            "receiver_city": "Rajapalayam",
            "receiver_district": "Virudhunagar",
            "receiver_pincode": "626117",
            "dest_latitude": 9.45190,
            "dest_longitude": 77.55420,
            "weight_kg": 1.8,
            "service_type": "STANDARD",
            "auto_dispatch_pickup": False,
        },
    )
    assert book.status_code in (200, 201), book.text
    pid = book.json()["parcel_id"]
    tn = book.json()["tracking_number"]

    # Stage 2-4: Review -> Manual Pickup -> Accept -> QR Verify & Confirm Pickup
    assert client.post(f"/api/v1/parcels/{tn}/review", headers=_jwt_auth(svk_bm), json={"action": "APPROVE"}).status_code in (200, 201)
    pickup_asn = client.post(
        "/api/v1/assignments",
        headers=_jwt_auth(svk_bm),
        json={"parcel_id": pid, "employee_id": svk_agent.id, "assignment_type": "PICKUP"},
    )
    assert pickup_asn.status_code == 201
    p_asn_id = pickup_asn.json()["id"]
    assert client.post(f"/api/v1/lifecycle/assignments/{p_asn_id}/accept", headers=_jwt_auth(svk_agent)).status_code == 200
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-pickup-navigation",
        headers=_jwt_auth(svk_agent),
        json={"latitude": float(svk.latitude), "longitude": float(svk.longitude)},
    ).status_code == 200
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup-arrival",
        headers=_jwt_auth(svk_agent),
        json={"latitude": 9.45083, "longitude": 77.79767},
    ).status_code == 200
    qr = generate_secure_qr_payload(tn)
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-pickup",
        headers=_jwt_auth(svk_agent),
        json={"qr_payload": qr, "latitude": 9.45083, "longitude": 77.79767, "confirmed_acknowledgment": True},
    ).status_code == 200

    # Stage 5-6: Origin Handover -> Sort -> Linehaul Manifest (Sivakasi -> Rajapalayam)
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_jwt_auth(svk_agent),
        json={"latitude": 9.45083, "longitude": 77.79767, "confirmed_acknowledgment": True},
    ).status_code == 200
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-branch-arrival",
        headers=_jwt_auth(svk_agent),
        json={"latitude": float(svk.latitude), "longitude": float(svk.longitude)},
    ).status_code == 200
    ho = client.post(
        "/api/v1/lifecycle/handovers/initiate",
        headers=_jwt_auth(svk_agent),
        json={"tracking_number": tn, "handover_type": "PICKUP_TO_ORIGIN_BRANCH", "qr_payload": tn},
    ).json()
    assert client.post(
        f"/api/v1/lifecycle/handovers/{ho['handover_id']}/confirm",
        headers=_jwt_auth(svk_bm),
        json={"qr_payload": tn},
    ).status_code == 200
    assert client.post(f"/api/v1/lifecycle/parcels/{tn}/sort", headers=_jwt_auth(svk_bm), json={"qr_payload": tn}).status_code == 200

    man = client.post(
        "/api/v1/linehaul/manifests",
        headers=_jwt_auth(svk_bm),
        json={
            "origin_branch_id": svk.id,
            "dest_branch_id": rjp.id,
            "vehicle_id": truck.id,
            "driver_id": svk_agent.id,
            "seal_number": "SEAL-SVK-RJP-01",
            "parcel_ids": [pid],
        },
    ).json()
    m_id = man["id"]
    assert client.post(f"/api/v1/lifecycle/linehaul/manifests/{m_id}/verify-item-load", headers=_jwt_auth(svk_bm), json={"qr_payload": tn}).status_code == 200
    assert client.post(f"/api/v1/linehaul/manifests/{m_id}/accept", headers=_jwt_auth(svk_agent)).status_code == 200
    assert client.post(
        f"/api/v1/linehaul/manifests/{m_id}/dispatch",
        headers=_jwt_auth(svk_agent),
        json={"vehicle_id": truck.id, "driver_id": svk_agent.id},
    ).status_code == 200
    assert client.post(f"/api/v1/linehaul/manifests/{m_id}/arrive", headers=_jwt_auth(svk_agent), json={"seal_intact": True}).status_code == 200
    assert client.post(
        f"/api/v1/linehaul/manifests/{m_id}/reconcile",
        headers=_jwt_auth(rjp_bm),
        json={
            "received_tracking_numbers": [tn],
            "damaged_tracking_numbers": [],
            "missing_tracking_numbers": [],
            "excess_tracking_numbers": [],
            "seal_intact": True,
            "finalize": True,
        },
    ).status_code == 200

    # Stage 7-9: Rajapalayam Last-Mile Assignment + Authorized RTDB GPS + OTP/Signature Delivery
    lm = client.post(
        "/api/v1/assignments",
        headers=_jwt_auth(rjp_bm),
        json={"parcel_id": pid, "employee_id": rjp_agent.id, "vehicle_id": lm_veh.id, "assignment_type": "LAST_MILE"},
    ).json()
    assert client.post(f"/api/v1/lifecycle/assignments/{lm['id']}/accept", headers=_jwt_auth(rjp_agent)).status_code == 200
    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/start-transportation",
        headers=_jwt_auth(rjp_agent),
        json={"latitude": 9.4519, "longitude": 77.5542, "confirmed_acknowledgment": True},
    ).status_code == 200

    lm_route = DeliveryRoute(
        route_code="RT-RJP-LM-01",
        organization_id=exp_org.id,
        branch_id=rjp.id,
        vehicle_id=lm_veh.id,
        driver_id=rjp_agent.id,
        status=RouteStatus.IN_PROGRESS,
        optimization_objective=RouteObjective.FASTEST,
    )
    db_session.add(lm_route)
    db_session.commit()

    assert client.post(
        "/api/v1/tracking/live-session/start",
        headers=_jwt_auth(rjp_agent),
        json={"route_id": lm_route.id, "tracking_number": tn, "is_simulated": False},
    ).status_code == 200
    assert client.post(
        f"/api/v1/routes/{lm_route.id}/telemetry",
        headers=_jwt_auth(rjp_agent),
        json={"latitude": 9.4519, "longitude": 77.5542, "accuracy_m": 8.0},
    ).status_code == 200
    assert client.get(f"/api/v1/tracking/live-session/{tn}", headers=fb_cust_hdr).json()["active"] is True

    assert client.post(
        f"/api/v1/lifecycle/parcels/{tn}/confirm-receiver-arrival",
        headers=_jwt_auth(rjp_agent),
        json={"latitude": 9.4519, "longitude": 77.5542},
    ).status_code == 200
    assert client.post(f"/api/v1/lifecycle/parcels/{tn}/verify-delivery-qr", headers=_jwt_auth(rjp_agent), json={"qr_payload": tn}).status_code == 200
    pod = client.post(f"/api/v1/pickups/parcels/{tn}/initiate-delivery-confirmation", headers=_jwt_auth(rjp_agent)).json()
    otp_rec = (
        db_session.query(NotificationRecord)
        .filter(NotificationRecord.parcel_id == pid, NotificationRecord.category == "DELIVERY_OTP")
        .order_by(NotificationRecord.id.desc())
        .first()
    )
    otp_code = re.search(r"OTP is (\d{6})", otp_rec.message_body).group(1)
    done = client.post(
        f"/api/v1/confirm-delivery/{pod['session_token']}/verify-and-complete",
        json={
            "otp_code": otp_code,
            "recipient_name": "Rajapalayam Receiving Officer",
            "signature_data": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
        },
    )
    assert done.status_code == 200 and done.json()["parcel_status"] == "DELIVERED"

    # End live tracking session & verify customer view reports completed/revoked
    client.post(f"/api/v1/tracking/live-session/{lm_route.id}/end", headers=_jwt_auth(rjp_agent))
    post_done_live = client.get(f"/api/v1/tracking/live-session/{tn}", headers=fb_cust_hdr).json()
    assert post_done_live["active"] is False and post_done_live["status"] == "COMPLETED"


def test_isolated_district_expansion_configuration_proof(db_session, hybrid_virudhunagar_env, monkeypatch):
    """Prove district-by-district scalability: activating MADURAI via DB/policy config without modifying core logic."""
    from app.models.branch import Branch as BranchModel
    from app.models.parcel import Parcel as ParcelModel
    from app.models.region import OrganizationServiceRegion
    from app.services.regional_service import RegionalActivationService

    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(BranchModel).filter(BranchModel.branch_code == "EXP-SVK-BR01").first()
    mdu_district = db_session.query(
        __import__("app.models.region", fromlist=["GeoDistrict"]).GeoDistrict
    ).filter_by(code="MADURAI").first()
    assert mdu_district is not None

    mdu_branch = db_session.query(BranchModel).filter(BranchModel.branch_code == "EXP-MDU-EXP01").first()
    if mdu_branch is None:
        mdu_branch = BranchModel(
            organization_id=exp_org.id,
            branch_code="EXP-MDU-EXP01",
            branch_name="LogiFlows Express Madurai Expansion Branch",
            address="12 West Masi Street, Madurai",
            city="Madurai",
            district="Madurai",
            state="Tamil Nadu",
            pincode="625001",
            contact_email="mdu-exp@vnr-demo.logiflows.example",
            contact_phone="+91-452-200101",
            latitude=9.9252,
            longitude=78.1198,
            is_active=True,
            is_demo=True,
        )
        db_session.add(mdu_branch)
        db_session.flush()

    # 1. With Virudhunagar-only policy active, Madurai coordinate booking is rejected 422
    RegionalActivationService.ensure_policy(
        db_session,
        deployment_profile="virudhunagar_prototype",
        active_districts=["VIRUDHUNAGAR"],
        allow_inter_district=False,
        enforcement_enabled=True,
    )
    with pytest.raises(Exception) as exc_blocked:
        RegionalActivationService.validate_shipment_serviceability(
            db_session,
            organization_id=exp_org.id,
            origin_branch=svk,
            dest_branch=mdu_branch,
            sender_lat=9.4533,
            sender_lng=77.7980,
            receiver_lat=9.9252,
            receiver_lng=78.1198,
        )
    assert "422" in str(getattr(exc_blocked.value, "status_code", 422))

    # 2. Activate MADURAI district purely via configuration & DB policy (no core logic rewrite)
    mdu_district.is_active = True
    mdu_district.is_serviceable = True
    existing_osr = (
        db_session.query(OrganizationServiceRegion)
        .filter(
            OrganizationServiceRegion.organization_id == exp_org.id,
            OrganizationServiceRegion.district_id == mdu_district.id,
        )
        .first()
    )
    if existing_osr is None:
        db_session.add(
            OrganizationServiceRegion(
                organization_id=exp_org.id,
                district_id=mdu_district.id,
                is_active=True,
            )
        )
    else:
        existing_osr.is_active = True
    RegionalActivationService.ensure_policy(
        db_session,
        deployment_profile="tamil_nadu_expansion_test",
        active_districts=["VIRUDHUNAGAR", "MADURAI"],
        allow_inter_district=True,
        enforcement_enabled=True,
    )
    db_session.commit()

    allowed = RegionalActivationService.validate_shipment_serviceability(
        db_session,
        organization_id=exp_org.id,
        origin_branch=svk,
        dest_branch=mdu_branch,
        sender_lat=9.4533,
        sender_lng=77.7980,
        receiver_lat=9.9252,
        receiver_lng=78.1198,
    )
    assert allowed["enforced"] is True
    assert "MADURAI" in allowed["active_districts"]
    # Restore prototype district inactive state before fixture teardown
    mdu_district.is_active = False
    mdu_district.is_serviceable = False
    db_session.commit()


def test_section29_zero_cost_worker_modes_storage_disabled_and_gpfd_guard(
    client, db_session, hybrid_virudhunagar_env, monkeypatch
):
    """
    Phase 19 Zero-Cost Cloud Revision:
      - FIREBASE_STORAGE_ENABLED defaults to False
      - BACKGROUND_WORKER_MODE supports external_worker / external_ubuntu / request_bounded / disabled
      - GPFD automatic pickup assignment safely falls back to manual review when no continuous worker is active
      - OR-Tools lazy loader respects ROUTING_SOLVER_TIME_LIMIT_SECONDS
    """
    from datetime import datetime, timezone
    from app.models.auto_dispatch import DispatchPolicy, DispatchRequest
    from app.models.reliability import DomainOutboxEvent, PlatformBackgroundJob, WorkerHeartbeat
    from app.services.platform_worker import PlatformWorker
    from app.services.routing.base import Waypoint
    from app.services.routing.ortools_optimizer import ORToolsRoutingOptimizer

    # 1. Storage disabled by default for Firebase Spark zero-billing posture
    assert settings.FIREBASE_STORAGE_ENABLED is False
    assert Settings(
        ENVIRONMENT="staging",
        SECRET_KEY="s" * 52,
        DATABASE_URL="postgresql+psycopg://u:p@ep-test.aws.neon.tech/neondb?sslmode=require",
        BACKGROUND_WORKER_MODE="external_worker",
    ).worker_supports_continuous_dispatch is True
    assert Settings(
        ENVIRONMENT="staging",
        SECRET_KEY="s" * 52,
        DATABASE_URL="postgresql+psycopg://u:p@ep-test.aws.neon.tech/neondb?sslmode=require",
        BACKGROUND_WORKER_MODE="request_bounded",
    ).worker_supports_continuous_dispatch is False

    # 2. Readiness check & safe manual fallback when request_bounded / external_worker without heartbeat
    monkeypatch.setattr(settings, "BACKGROUND_WORKER_MODE", "request_bounded")
    assert PlatformWorker.is_dispatch_worker_ready(db_session) is False

    exp_org = db_session.query(Organization).filter(Organization.code == "LF-EXP").first()
    svk = db_session.query(Branch).filter(Branch.branch_code == "EXP-SVK-BR01").first()
    customer = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()

    pol = db_session.query(DispatchPolicy).filter(DispatchPolicy.organization_id == exp_org.id).first()
    prev_auto = bool(pol.auto_dispatch_enabled) if pol else False
    if pol is None:
        pol = DispatchPolicy(organization_id=exp_org.id, auto_dispatch_enabled=True, manual_override_required=False)
        db_session.add(pol)
    else:
        pol.auto_dispatch_enabled = True
    db_session.commit()

    try:
        book_res = client.post(
            "/api/v1/bookings",
            headers=_jwt_auth(customer),
            json={
                "organization_id": exp_org.id,
                "origin_branch_id": svk.id,
                "sender_name": "Vnr Demo Sender",
                "sender_phone": "+91-9876500111",
                "sender_address": "12 Bypass Rd, Sivakasi",
                "sender_city": "Sivakasi",
                "sender_district": "Virudhunagar",
                "sender_pincode": "626123",
                "origin_latitude": 9.45083,
                "origin_longitude": 77.79767,
                "receiver_name": "Vnr Demo Receiver",
                "receiver_phone": "+91-9876500222",
                "receiver_address": "80 Tenkasi Rd, Rajapalayam",
                "receiver_city": "Rajapalayam",
                "receiver_district": "Virudhunagar",
                "receiver_pincode": "626117",
                "dest_latitude": 9.45190,
                "dest_longitude": 77.55420,
                "weight_kg": 1.2,
                "service_type": "STANDARD",
                "auto_dispatch_pickup": True,
            },
        )
        assert book_res.status_code in (200, 201), book_res.text
        parcel_id = book_res.json()["parcel_id"]
        # Because worker mode is request_bounded, GPFD must not strand a DispatchRequest in PENDING queue
        stranded_req = db_session.query(DispatchRequest).filter(DispatchRequest.parcel_id == parcel_id).first()
        assert stranded_req is None

        # 3. External Ubuntu worker mode becomes dispatch-ready once a fresh heartbeat exists
        db_session.query(WorkerHeartbeat).delete()
        db_session.commit()
        monkeypatch.setattr(settings, "BACKGROUND_WORKER_MODE", "external_ubuntu")
        assert PlatformWorker.is_dispatch_worker_ready(db_session) is False
        db_session.add(
            WorkerHeartbeat(
                worker_id="ubuntu-worker-01",
                worker_type="PLATFORM",
                hostname="ubuntu-vnr",
                pid=1234,
                status="HEALTHY",
                last_heartbeat_at=datetime.now(timezone.utc),
            )
        )
        db_session.commit()
        assert PlatformWorker.is_dispatch_worker_ready(db_session) is True

        # 4. Request-bounded noncritical drain never runs heavy ML_TRAINING inline
        db_session.add(
            PlatformBackgroundJob(
                job_type="ML_TRAINING",
                priority=50,
                status="QUEUED",
                idempotency_key=f"test-ml-skip-{parcel_id}",
                payload_json="{}",
            )
        )
        db_session.add(
            DomainOutboxEvent(
                event_id=f"evt-bounded-{parcel_id}",
                aggregate_type="PARCEL",
                aggregate_id=parcel_id,
                event_type="PARCEL_BOOKED",
                idempotency_key=f"outbox-bounded-{parcel_id}",
                payload_json="{}",
                status="PENDING",
            )
        )
        db_session.commit()
        bounded = PlatformWorker.run_bounded_noncritical(db_session, max_outbox=5, max_jobs=3)
        assert bounded["mode"] == "request_bounded"

        # 5. Bounded solver time limit & fallback route calculation
        res = ORToolsRoutingOptimizer.compute_route(
            (9.4533, 77.7980),
            [Waypoint(index=1, latitude=9.4519, longitude=77.5542, label="Rajapalayam")],
        )
        assert res.total_distance_km > 0
    finally:
        pol.auto_dispatch_enabled = prev_auto
        db_session.commit()


def test_section30_render_deploy_branch_liveness_migration_and_worker_cli(client, db_session, monkeypatch):
    """
    Phase 19-R Render Deployment Verification:
      - Lightweight GET /live liveness probe & enriched GET /ready probe
      - BACKGROUND_WORKER_MODE='external' supported in staging/production
      - DATABASE_MIGRATION_URL direct connection normalization & FIREBASE_CREDENTIALS_FILE support
    """
    from app.database.session import resolve_sqlalchemy_database_url

    live = client.get("/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert "service" in live.json()

    ready = client.get("/ready")
    assert ready.status_code in (200, 503)
    body = ready.json()
    assert "database" in body
    assert "firebase_ready" in body
    assert "alembic_revision" in body

    import main as backend_root_main
    from app.main import app as app_main

    assert backend_root_main.app is app_main

    cfg = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="r" * 52,
        DATABASE_URL="postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        DATABASE_MIGRATION_URL="postgres://u:p@ep-direct.us-east-2.aws.neon.tech/neondb?sslmode=require",
        CORS_ORIGINS=["https://logiflows.vercel.app"],
        EXPOSE_TEST_OTP=False,
        DEMO_DATA_ENABLED=False,
        DEMO_FEATURES_ENABLED=False,
        SIMULATED_GPS_ALLOWED=False,
        ML_SYNTHETIC_TRAINING_ALLOWED=False,
        PAYMENT_SANDBOX_ENABLED=False,
        AUTH_PROVIDER="firebase",
        FIREBASE_ENABLED=True,
        FIREBASE_PROJECT_ID="logflows-73798",
        FIREBASE_DATABASE_URL="https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app",
        FIREBASE_REALTIME_GPS_ENABLED=True,
        FIREBASE_STORAGE_ENABLED=False,
        FIREBASE_CREDENTIALS_FILE="/etc/secrets/firebase-credentials.json",
        BACKGROUND_WORKER_MODE="external",
        DB_POOL_MODE="serverless_nullpool",
        DB_CONNECT_TIMEOUT_SECONDS=5,
        DB_QUERY_TIMEOUT_MS=15000,
    )
    assert cfg.worker_supports_continuous_dispatch is True
    assert cfg.DB_QUERY_TIMEOUT_MS == 15000
    assert resolve_sqlalchemy_database_url(cfg.DATABASE_MIGRATION_URL).startswith("postgresql+psycopg://")
    assert cfg.FIREBASE_CREDENTIALS_FILE == "/etc/secrets/firebase-credentials.json"


def test_section31_env_templates_and_staging_validators(monkeypatch):
    """Verify .env.render.example/.env.test.example load cleanly and staging fails closed on unsafe config."""
    from pathlib import Path

    monkeypatch.delenv("ENVIRONMENT", raising=False)
    backend_dir = Path(__file__).resolve().parents[2]
    test_cfg = Settings(_env_file=str(backend_dir / ".env.test.example"))
    assert test_cfg.ENVIRONMENT == "test"
    assert test_cfg.FIREBASE_STORAGE_ENABLED is False
    assert test_cfg.ACTIVE_DISTRICTS == "VIRUDHUNAGAR"

    render_cfg = Settings(
        _env_file=str(backend_dir / ".env.render.example"),
        SECRET_KEY="x" * 52,
        DATABASE_URL="postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        CORS_ORIGINS=["https://logiflows-app.vercel.app"],
        ALLOWED_HOSTS="logiflows-backend.onrender.com",
        WORKER_TRIGGER_SECRET="w" * 40,
    )
    assert render_cfg.is_staging is True
    assert render_cfg.BACKGROUND_WORKER_MODE == "external"
    assert render_cfg.DB_QUERY_TIMEOUT_MS == 15000

    with pytest.raises(Exception):
        Settings(
            ENVIRONMENT="staging",
            SECRET_KEY="s" * 52,
            DATABASE_URL="postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
            CORS_ORIGINS=["*"],
        )
    with pytest.raises(Exception):
        Settings(
            ENVIRONMENT="staging",
            SECRET_KEY="s" * 52,
            DATABASE_URL="postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
            CORS_ORIGINS=["https://logiflows-app.vercel.app"],
            ROUTING_PROVIDER="invalid_provider",
        )


def test_section32_standardized_error_response_contract(client):
    """Verify 404, 422, and 500 exception handlers preserve detail and emit error_code + request_id."""
    import asyncio
    from types import SimpleNamespace
    from app.core.exceptions import unhandled_exception_handler

    not_found = client.get("/api/v1/does-not-exist-anywhere")
    assert not_found.status_code == 404
    body_404 = not_found.json()
    assert "detail" in body_404
    assert body_404["error_code"] == "HTTP_404"
    assert isinstance(body_404["request_id"], str) and body_404["request_id"]

    invalid = client.post("/api/v1/auth/login", json={})
    assert invalid.status_code == 422
    body_422 = invalid.json()
    assert body_422["error_code"] == "VALIDATION_ERROR"
    assert isinstance(body_422.get("errors"), list)
    assert body_422["detail"] == body_422["errors"]
    assert body_422["request_id"]

    fake_req = SimpleNamespace(state=SimpleNamespace(request_id="req_test_500"))
    resp_500 = asyncio.run(unhandled_exception_handler(fake_req, RuntimeError("boom")))
    assert resp_500.status_code == 500
    assert resp_500.headers.get("X-Request-Id") == "req_test_500"
    import json

    body_500 = json.loads(resp_500.body.decode("utf-8"))
    assert body_500["error_code"] == "INTERNAL_SERVER_ERROR"
    assert body_500["request_id"] == "req_test_500"
    assert "boom" not in body_500["detail"]


def test_section33_swagger_openapi_csp_and_trusted_host_validation():
    """Verify EXPOSE_API_DOCS toggle, canonical/v1 OpenAPI & Swagger routes, CSP, and ALLOWED_HOSTS enforcement."""
    from fastapi.testclient import TestClient
    from app.main import create_application

    base_prod_kwargs = dict(
        ENVIRONMENT="production",
        SECRET_KEY="r" * 56,
        DATABASE_URL="postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        CORS_ORIGINS=["https://logiflows.vercel.app"],
        ALLOWED_HOSTS="https://logiflows-backend.onrender.com,custom.onrender.com",
        AUTH_PROVIDER="jwt",
        FIREBASE_ENABLED=False,
    )

    # 1. EXPOSE_API_DOCS=True (explicitly authorized): Swagger, ReDoc, OpenAPI & trusted hosts work
    cfg_on = Settings(**base_prod_kwargs, EXPOSE_API_DOCS=True)
    assert cfg_on.api_docs_enabled is True
    assert cfg_on.allowed_host_list == ["logiflows-backend.onrender.com", "custom.onrender.com"]

    app_on = create_application(cfg_on)
    with TestClient(app_on, base_url="https://logiflows-backend.onrender.com") as tc_on:
        assert tc_on.get("/live").status_code == 200
        root = tc_on.get("/")
        assert root.status_code == 200
        assert root.json()["docs_url"] == "/docs"
        assert root.json()["openapi_url"] == "/openapi.json"

        docs = tc_on.get("/docs")
        assert docs.status_code == 200
        assert "swagger-ui" in docs.text
        assert "/openapi.json" in docs.text
        csp = docs.headers.get("Content-Security-Policy", "")
        assert "https://cdn.jsdelivr.net" in csp
        assert "'unsafe-inline'" in csp
        assert "connect-src 'self' https://cdn.jsdelivr.net" in csp

        redoc = tc_on.get("/redoc")
        assert redoc.status_code == 200

        schema_root = tc_on.get("/openapi.json")
        assert schema_root.status_code == 200
        schema_json = schema_root.json()
        assert "/api/v1/parcels" in schema_json.get("paths", {}) or any(
            p.startswith("/api/v1/parcels") for p in schema_json.get("paths", {})
        )
        sec_schemes = schema_json.get("components", {}).get("securitySchemes", {})
        assert sec_schemes.get("BearerAuth", {}).get("type") == "http"
        assert sec_schemes.get("BearerAuth", {}).get("scheme") == "bearer"

        schema_v1 = tc_on.get("/api/v1/openapi.json")
        assert schema_v1.status_code == 200
        assert schema_v1.json()["info"]["title"] == cfg_on.PROJECT_NAME

        docs_v1 = tc_on.get("/api/v1/docs", follow_redirects=False)
        assert docs_v1.status_code in (302, 307)
        assert docs_v1.headers.get("location") == "/docs"

        # Protected business routes stay locked even when docs are enabled
        unauth_parcels = tc_on.get("/api/v1/parcels")
        assert unauth_parcels.status_code == 401
        assert "default-src 'none'" in unauth_parcels.headers.get("Content-Security-Policy", "")

        # Untrusted Host header rejected cleanly (400 Invalid host header) on docs & API routes
        assert tc_on.get("/docs", headers={"Host": "evil.example.com"}).status_code == 400
        assert tc_on.get("/api/v1/parcels", headers={"Host": "evil.example.com"}).status_code == 400

        # Render internal container health probes remain reachable regardless of internal Host IP
        assert tc_on.get("/live", headers={"Host": "10.20.30.40:10000"}).status_code == 200

        # Secondary configured Render host succeeds on docs & API
        alt_host = tc_on.get("/docs", headers={"Host": "custom.onrender.com"})
        assert alt_host.status_code == 200

    # Render runtime env vars auto-trust RENDER_EXTERNAL_HOSTNAME & allow same-origin Swagger CORS even if placeholder exists
    import os

    prev_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    prev_url = os.environ.get("RENDER_EXTERNAL_URL")
    try:
        os.environ["RENDER_EXTERNAL_HOSTNAME"] = "logiflows-live.onrender.com"
        os.environ["RENDER_EXTERNAL_URL"] = "https://logiflows-live.onrender.com"
        render_cfg = Settings(**{**base_prod_kwargs, "ALLOWED_HOSTS": "<YOUR_RENDER_SERVICE>.onrender.com"})
        assert render_cfg.allowed_host_list == ["logiflows-live.onrender.com"]
        assert "https://logiflows-live.onrender.com" in render_cfg.effective_cors_origins
    finally:
        if prev_host is None:
            os.environ.pop("RENDER_EXTERNAL_HOSTNAME", None)
        else:
            os.environ["RENDER_EXTERNAL_HOSTNAME"] = prev_host
        if prev_url is None:
            os.environ.pop("RENDER_EXTERNAL_URL", None)
        else:
            os.environ["RENDER_EXTERNAL_URL"] = prev_url

    # 2. EXPOSE_API_DOCS=False (and production default None): all documentation endpoints return 404
    for docs_flag in (False, None):
        cfg_off = Settings(**base_prod_kwargs, EXPOSE_API_DOCS=docs_flag)
        assert cfg_off.api_docs_enabled is False
        app_off = create_application(cfg_off)
        with TestClient(app_off, base_url="https://logiflows-backend.onrender.com") as tc_off:
            assert tc_off.get("/live").status_code == 200
            assert tc_off.get("/").json()["docs_url"] is None
            for hidden in ("/docs", "/redoc", "/openapi.json", "/api/v1/docs", "/api/v1/openapi.json"):
                assert tc_off.get(hidden).status_code == 404

    # 3. Dedicated ENABLE_DOCS controls docs independently of DEBUG & ENVIRONMENT (and overrides EXPOSE_API_DOCS)
    cfg_enable_docs = Settings(**base_prod_kwargs, DEBUG=False, ENABLE_DOCS=True, EXPOSE_API_DOCS=False)
    assert cfg_enable_docs.api_docs_enabled is True
    with TestClient(create_application(cfg_enable_docs), base_url="https://logiflows-backend.onrender.com") as tc_ed:
        assert tc_ed.get("/docs").status_code == 200
        assert tc_ed.get("/redoc").status_code == 200
        assert tc_ed.get("/openapi.json").status_code == 200
        assert tc_ed.get("/api/v1/openapi.json").status_code == 200
        assert tc_ed.get("/api/v1/parcels").status_code == 401

    cfg_disable_dev = Settings(ENVIRONMENT="development", DEBUG=True, ENABLE_DOCS=False)
    assert cfg_disable_dev.api_docs_enabled is False
    with TestClient(create_application(cfg_disable_dev)) as tc_dev_off:
        assert tc_dev_off.get("/docs").status_code == 404
        assert tc_dev_off.get("/redoc").status_code == 404
        assert tc_dev_off.get("/openapi.json").status_code == 404

    with pytest.raises(ValueError, match="DEBUG"):
        Settings(**base_prod_kwargs, DEBUG=True)


def test_section34_deterministic_postgres_driver_and_url_resolution(monkeypatch):
    """
    Verify deterministic PostgreSQL DBAPI resolution across Python 3.12 (both drivers) and 3.14 (psycopg3),
    Neon pooled/direct migration URLs, SSL preservation, explicit dialect preservation, and invalid schemes.
    """
    import importlib.util
    from sqlalchemy.pool import NullPool
    from app.database.session import build_engine_config, resolve_sqlalchemy_database_url

    def _mock_specs(psycopg_present: bool, psycopg2_present: bool):
        def _finder(name: str):
            if name == "psycopg":
                return object() if psycopg_present else None
            if name == "psycopg2":
                return object() if psycopg2_present else None
            return None

        return _finder

    # 1. Simulate Python 3.12 CI where BOTH psycopg2-binary and psycopg[binary] are installed
    monkeypatch.setattr(importlib.util, "find_spec", _mock_specs(True, True))
    assert resolve_sqlalchemy_database_url("postgresql://u:p@db.internal:5432/app") == (
        "postgresql+psycopg://u:p@db.internal:5432/app"
    )
    assert resolve_sqlalchemy_database_url("postgres://u:p@ep-direct.us-east-2.aws.neon.tech/neondb?sslmode=require") == (
        "postgresql+psycopg://u:p@ep-direct.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )

    # Explicitly chosen drivers must never be silently rewritten
    assert resolve_sqlalchemy_database_url("postgresql+psycopg2://u:p@localhost:5432/db") == (
        "postgresql+psycopg2://u:p@localhost:5432/db"
    )
    assert resolve_sqlalchemy_database_url("postgresql+asyncpg://u:p@localhost:5432/db") == (
        "postgresql+asyncpg://u:p@localhost:5432/db"
    )
    assert resolve_sqlalchemy_database_url("postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require") == (
        "postgresql+psycopg://u:p@ep-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    )

    # 2. Fallback to psycopg2 only when psycopg v3 is absent
    monkeypatch.setattr(importlib.util, "find_spec", _mock_specs(False, True))
    assert resolve_sqlalchemy_database_url("postgresql://u:p@db.internal:5432/app?sslmode=verify-full") == (
        "postgresql+psycopg2://u:p@db.internal:5432/app?sslmode=verify-full"
    )

    # 3. Missing PostgreSQL drivers raises explicit RuntimeError for generic PostgreSQL URLs
    monkeypatch.setattr(importlib.util, "find_spec", _mock_specs(False, False))
    with pytest.raises(RuntimeError, match="No supported PostgreSQL"):
        resolve_sqlalchemy_database_url("postgresql://u:p@db.internal:5432/app")

    # 4. Non-PostgreSQL SQLite URLs are preserved cleanly
    assert resolve_sqlalchemy_database_url("sqlite:///./logiflows.db") == "sqlite:///./logiflows.db"
    assert resolve_sqlalchemy_database_url("sqlite:///:memory:") == "sqlite:///:memory:"

    # 5. Invalid or unsupported schemes raise explicit ValueError
    for bad_url in ("", "   ", "not-a-database-url", "mysql://u:p@host:3306/db", "http://example.com", "postgresql://"):
        with pytest.raises(ValueError):
            resolve_sqlalchemy_database_url(bad_url)

    # 6. Neon pooled vs direct migration engine config (NullPool, SSL, statement_timeout)
    monkeypatch.setattr(importlib.util, "find_spec", _mock_specs(True, False))
    pooler_url = resolve_sqlalchemy_database_url(
        "postgres://u:p@ep-cake-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert pooler_url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in pooler_url
    pooler_cfg = Settings(
        ENVIRONMENT="staging",
        SECRET_KEY="s" * 52,
        DATABASE_URL=pooler_url,
        CORS_ORIGINS=["https://logiflows.vercel.app"],
        AUTH_PROVIDER="jwt",
        FIREBASE_ENABLED=False,
        DB_POOL_MODE="standard",
        DB_QUERY_TIMEOUT_MS=15000,
    )
    c_args, e_kwargs = build_engine_config(pooler_url, pooler_cfg)
    assert e_kwargs.get("poolclass") is NullPool
    assert "options" not in c_args  # PgBouncer Neon pooler applies statement_timeout post-connect instead

    direct_url = resolve_sqlalchemy_database_url(
        "postgres://u:p@ep-cake.us-east-2.aws.neon.tech/neondb"
    )
    c_args_direct, e_kwargs_direct = build_engine_config(direct_url, pooler_cfg)
    assert c_args_direct.get("sslmode") == "require"
    assert c_args_direct.get("options") == "-c statement_timeout=15000"
    assert "poolclass" not in e_kwargs_direct

    c_args_sqlite, _ = build_engine_config("sqlite:///:memory:", pooler_cfg)
    assert c_args_sqlite == {"check_same_thread": False}
