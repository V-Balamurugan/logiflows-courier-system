"""Comprehensive regression tests for Phase 19 Firebase Customer Authentication, Isolation, Security & Migration."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import base64
import json

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import get_password_hash
from app.integrations.firebase_auth import set_test_token_verifier
from app.models.enums import UserRole
from app.models.parcel import Parcel
from app.models.user import User


def _make_rs256_like_token(payload_tag: str = "tok") -> str:
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "kid": "test-kid-1"}).encode()).decode().rstrip("=")
    bdy = base64.urlsafe_b64encode(json.dumps({"sub": payload_tag}).encode()).decode().rstrip("=")
    return f"{hdr}.{bdy}.sig"


def test_firebase_customer_registration_verification_guard_and_idempotency(
    client,
    db_session,
    branchmanager_headers,
    monkeypatch,
):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)

    tokens_map = {
        "fb-unverified-tok": {
            "uid": "fb-uid-cust-001",
            "email": "Karthik.Buyer@Example.com",
            "email_verified": False,
            "aud": settings.FIREBASE_PROJECT_ID or "logflows-73798",
            "firebase": {"sign_in_provider": "password"},
        },
        "fb-verified-tok": {
            "uid": "fb-uid-cust-001",
            "email": "Karthik.Buyer@Example.com",
            "email_verified": True,
            "aud": settings.FIREBASE_PROJECT_ID or "logflows-73798",
            "firebase": {"sign_in_provider": "password"},
        },
    }

    def verifier(tok: str, _check_revoked: bool):
        if tok not in tokens_map:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Firebase token")
        return tokens_map[tok]

    set_test_token_verifier(verifier)
    try:
        # 1. Terms required
        bad_terms = client.post(
            f"{settings.API_V1_STR}/auth/firebase/register",
            json={
                "firebase_id_token": "fb-unverified-tok",
                "full_name": "Karthik Buyer",
                "phone": "+91 9876543210",
                "accepted_terms": False,
            },
        )
        assert bad_terms.status_code == 422

        # 2. Valid customer registration (unverified initially)
        reg = client.post(
            f"{settings.API_V1_STR}/auth/firebase/register",
            json={
                "firebase_id_token": "fb-unverified-tok",
                "full_name": "Karthik Buyer",
                "phone": "+91 9876543210",
                "company_name": "Sivakasi Fireboxes",
                "default_address": "12 Gandhi Rd, Sivakasi",
                "accepted_terms": True,
            },
        )
        assert reg.status_code == 201
        body = reg.json()
        assert body["user"]["role"] == "CUSTOMER"
        assert body["user"]["email"] == "karthik.buyer@example.com"
        assert body["user"]["auth_provider"] == "firebase"
        assert body["requires_email_verification"] is True
        assert body["requires_profile_completion"] is False

        # 3. Idempotent retry returns same customer cleanly without duplicate row
        retry = client.post(
            f"{settings.API_V1_STR}/auth/firebase/register",
            json={
                "firebase_id_token": "fb-unverified-tok",
                "full_name": "Karthik Buyer Updated",
                "phone": "+91 9876543210",
                "accepted_terms": True,
            },
        )
        assert retry.status_code == 201
        assert retry.json()["user"]["id"] == body["user"]["id"]
        assert db_session.query(User).filter(User.email == "karthik.buyer@example.com").count() == 1

        # 4. Unverified customer can check /me and sync profile, but CANNOT book/list parcels or initiate payment
        unv_hdrs = {"Authorization": f"Bearer {_make_rs256_like_token('unv')}"}
        # Use direct RS256-like header token mapped via verifier for get_current_user
        tokens_map[_make_rs256_like_token("unv")] = tokens_map["fb-unverified-tok"]
        me_res = client.get(f"{settings.API_V1_STR}/auth/me", headers=unv_hdrs)
        assert me_res.status_code == 200

        blocked_list = client.get(f"{settings.API_V1_STR}/parcels", headers=unv_hdrs)
        assert blocked_list.status_code == 403

        blocked_hist = client.get(f"{settings.API_V1_STR}/customers/me/parcels", headers=unv_hdrs)
        assert blocked_hist.status_code == 403

        blocked_pay = client.post(
            f"{settings.API_V1_STR}/payments/orders",
            json={"parcel_id": 1, "provider": "SANDBOX", "payment_method": "UPI"},
            headers=unv_hdrs,
        )
        assert blocked_pay.status_code == 403

        # 5. Customer verifies email -> refreshes token -> login syncs verification and unlocks parcel listing
        ver_login = client.post(
            f"{settings.API_V1_STR}/auth/firebase/login",
            json={"firebase_id_token": "fb-verified-tok"},
        )
        assert ver_login.status_code == 200
        assert ver_login.json()["requires_email_verification"] is False

        ver_tok = _make_rs256_like_token("ver")
        tokens_map[ver_tok] = tokens_map["fb-verified-tok"]
        ok_list = client.get(
            f"{settings.API_V1_STR}/parcels",
            headers={"Authorization": f"Bearer {ver_tok}"},
        )
        assert ok_list.status_code == 200
    finally:
        set_test_token_verifier(None)


def test_google_signin_provisioning_and_profile_completion_flow(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)

    google_tok = _make_rs256_like_token("google1")
    claims = {
        google_tok: {
            "uid": "fb-google-uid-99",
            "email": "priya.google@example.com",
            "email_verified": True,
            "name": "Priya Natarajan",
            "firebase": {"sign_in_provider": "google.com"},
        }
    }
    set_test_token_verifier(lambda t, _c: claims[t])
    try:
        res = client.post(
            f"{settings.API_V1_STR}/auth/firebase/login",
            json={"firebase_id_token": google_tok},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["user"]["role"] == "CUSTOMER"
        assert data["requires_email_verification"] is False
        assert data["requires_profile_completion"] is True

        sync = client.post(
            f"{settings.API_V1_STR}/auth/firebase/sync-profile",
            json={"phone": "+91 9988776655", "default_pickup_address": "88 Main St, Rajapalayam"},
            headers={"Authorization": f"Bearer {google_tok}"},
        )
        assert sync.status_code == 200
        assert sync.json()["requires_profile_completion"] is False
        assert sync.json()["user"]["phone"] == "+91 9988776655"
    finally:
        set_test_token_verifier(None)


def test_firebase_token_security_invalid_expired_revoked_and_staff_isolation(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)

    # Create deactivated customer and revoked customer
    disabled_cust = User(
        email="disabled.fb@example.com",
        hashed_password=get_password_hash("Unused123!"),
        full_name="Disabled Customer",
        role=UserRole.CUSTOMER,
        is_active=False,
        auth_provider="firebase",
        firebase_uid="fb-disabled-uid",
        email_verified=True,
        firebase_email_verified=True,
    )
    revoked_cust = User(
        email="revoked.fb@example.com",
        hashed_password=get_password_hash("Unused123!"),
        full_name="Revoked Customer",
        role=UserRole.CUSTOMER,
        is_active=True,
        auth_provider="firebase",
        firebase_uid="fb-revoked-uid",
        email_verified=True,
        firebase_email_verified=True,
        tokens_valid_after=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db_session.add_all([disabled_cust, revoked_cust])
    db_session.commit()

    def verifier(tok: str, _chk: bool):
        if tok == "fb-expired-token":
            raise HTTPException(status_code=401, detail="Firebase token has expired")
        if tok == "fb-wrong-project":
            raise HTTPException(status_code=401, detail="Firebase token belongs to an unauthorized project")
        if tok == "fb-disabled-token":
            return {"uid": "fb-disabled-uid", "email": "disabled.fb@example.com", "email_verified": True}
        if tok == "fb-revoked-token":
            return {
                "uid": "fb-revoked-uid",
                "email": "revoked.fb@example.com",
                "email_verified": True,
                "auth_time": int((datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp()),
            }
        raise HTTPException(status_code=401, detail="Invalid Firebase token")

    set_test_token_verifier(verifier)
    try:
        # 1. Malformed token NEVER falls back cleanly or authenticates
        r_bad = client.get(f"{settings.API_V1_STR}/auth/me", headers={"Authorization": "Bearer not-a-valid-jwt"})
        assert r_bad.status_code == 401

        # 2. RS256 token rejected by Firebase verifier NEVER falls back to legacy JWT
        r_rs = client.get(
            f"{settings.API_V1_STR}/auth/me",
            headers={"Authorization": f"Bearer {_make_rs256_like_token('bad')}"},
        )
        assert r_rs.status_code == 401

        # 3. Expired, wrong project, disabled, revoked tokens rejected properly
        assert client.post(f"{settings.API_V1_STR}/auth/firebase/login", json={"firebase_id_token": "fb-expired-token"}).status_code == 401
        assert client.post(f"{settings.API_V1_STR}/auth/firebase/login", json={"firebase_id_token": "fb-wrong-project"}).status_code == 401
        assert client.post(f"{settings.API_V1_STR}/auth/firebase/login", json={"firebase_id_token": "fb-disabled-token"}).status_code == 403
        assert client.post(f"{settings.API_V1_STR}/auth/firebase/login", json={"firebase_id_token": "fb-revoked-token"}).status_code == 401
    finally:
        set_test_token_verifier(None)


def test_legacy_customer_ownership_verified_migration_and_staff_login_preserved(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "hybrid")
    monkeypatch.setattr(settings, "FIREBASE_ENABLED", True)

    legacy_cust = User(
        email="legacy.cust@example.com",
        hashed_password=get_password_hash("LegacyPass123"),
        full_name="Legacy Loyal Customer",
        phone="9876500111",
        role=UserRole.CUSTOMER,
        is_active=True,
        auth_provider="jwt",
        email_verified=True,
    )
    staff_mgr = User(
        email="mgr.keepjwt@logiflows.com",
        hashed_password=get_password_hash("Logi@123"),
        full_name="Virudhunagar Branch Manager",
        role=UserRole.BRANCH_MANAGER,
        is_active=True,
        auth_provider="jwt",
    )
    db_session.add_all([legacy_cust, staff_mgr])
    db_session.commit()
    db_session.refresh(legacy_cust)

    set_test_token_verifier(
        lambda tok, _chk: (
            {
                "uid": "fb-migrated-uid-1",
                "email": "legacy.cust@example.com",
                "email_verified": True,
                "firebase": {"sign_in_provider": "password"},
            }
            if tok == "migrate-cust-tok"
            else {
                "uid": "fb-staff-attempt-uid",
                "email": "mgr.keepjwt@logiflows.com",
                "email_verified": True,
            }
        )
    )
    try:
        # 1. Login collision without password verification -> 409 ACCOUNT_MIGRATION_REQUIRED
        col = client.post(
            f"{settings.API_V1_STR}/auth/firebase/login",
            json={"firebase_id_token": "migrate-cust-tok"},
        )
        assert col.status_code == 409
        assert "ACCOUNT_MIGRATION_REQUIRED" in col.json()["detail"]

        # 2. Wrong legacy password blocked -> 401
        bad_pw = client.post(
            f"{settings.API_V1_STR}/auth/firebase/migrate-existing",
            json={"firebase_id_token": "migrate-cust-tok", "legacy_password": "WrongPassword!"},
        )
        assert bad_pw.status_code == 401

        # 3. Attempting to migrate staff account blocked -> 403
        staff_blk = client.post(
            f"{settings.API_V1_STR}/auth/firebase/migrate-existing",
            json={"firebase_id_token": "fb-staff-token-01", "legacy_password": "Logi@123"},
        )
        assert staff_blk.status_code == 403

        # 4. Valid legacy password links Firebase UID preserving exact User.id
        ok = client.post(
            f"{settings.API_V1_STR}/auth/firebase/migrate-existing",
            json={"firebase_id_token": "migrate-cust-tok", "legacy_password": "LegacyPass123"},
        )
        assert ok.status_code == 200
        assert ok.json()["user"]["id"] == legacy_cust.id
        assert ok.json()["user"]["auth_provider"] == "firebase"

        # 5. Staff JWT login continues working untouched
        mgr_login = client.post(
            f"{settings.API_V1_STR}/auth/login",
            json={"email": "mgr.keepjwt@logiflows.com", "password": "Logi@123"},
        )
        assert mgr_login.status_code == 200
        assert "access_token" in mgr_login.json()
    finally:
        set_test_token_verifier(None)
