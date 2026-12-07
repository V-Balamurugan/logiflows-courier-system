"""Phase 15.99 production readiness, credential isolation, logging, and hardening tests."""
from __future__ import annotations

import logging
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

from app.core.config import Settings, settings
from app.core.logging_config import JsonFormatter, redact_sensitive_text
from app.core.security import create_access_token, create_refresh_token, get_password_hash
from app.database.init_db import init_production_db
from app.models.enums import UserRole
from app.models.organization import Organization
from app.models.user import User
from app.services import broadcaster as bc_module


def test_production_rejects_weak_db_and_demo_flags():
    """Verify fail-fast production guards on DB credentials, test OTP, and demo flags."""
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 48,
            DATABASE_URL="postgresql://logiflows_user:logiflows_pass@postgres:5432/prod",
            CORS_ORIGINS=["https://ops.example.com"],
        )

    with pytest.raises(ValueError, match="EXPOSE_TEST_OTP"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 48,
            DATABASE_URL="postgresql://app_user:strong_prod_secret@postgres:5432/prod",
            CORS_ORIGINS=["https://ops.example.com"],
            EXPOSE_TEST_OTP=True,
        )

    with pytest.raises(ValueError, match="DEMO_FEATURES_ENABLED"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 48,
            DATABASE_URL="postgresql://app_user:strong_prod_secret@postgres:5432/prod",
            CORS_ORIGINS=["https://ops.example.com"],
            DEMO_FEATURES_ENABLED=True,
        )

    with pytest.raises(ValueError, match="SIMULATED_GPS_ALLOWED"):
        Settings(
            ENVIRONMENT="production",
            SECRET_KEY="x" * 48,
            DATABASE_URL="postgresql://app_user:strong_prod_secret@postgres:5432/prod",
            CORS_ORIGINS=["https://ops.example.com"],
            SIMULATED_GPS_ALLOWED=True,
        )

    prod_cfg = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="y" * 48,
        DATABASE_URL="postgresql://app_user:strong_prod_secret@postgres:5432/prod",
        CORS_ORIGINS=["https://ops.example.com"],
    )
    assert prod_cfg.is_production is True
    assert prod_cfg.demo_features_active is False
    assert prod_cfg.simulated_gps_permitted is False
    assert prod_cfg.api_docs_enabled is False


def test_health_ready_and_request_id_headers(client):
    """Health & readiness endpoints report DB/migration status cleanly with X-Request-Id tracing."""
    h = client.get("/health")
    assert h.status_code == 200
    assert h.headers.get("X-Request-Id")
    body = h.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"
    assert body["workflow_mode"] == "manual"

    r = client.get("/ready")
    assert r.status_code in (200, 503)
    assert "database" in r.json()
    assert "redis" in r.json()


def test_refresh_token_rejected_after_password_change(db_session, client):
    """Changing password invalidates previously minted refresh tokens via tokens_valid_after."""
    uid = uuid.uuid4().hex[:6].lower()
    u = User(
        email=f"hardening_{uid}@logiflows.in",
        hashed_password=get_password_hash("InitialStrong@99"),
        full_name="Hardening Staff",
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    db_session.add(u)
    db_session.commit()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": u.email, "password": "InitialStrong@99"},
    )
    assert login_res.status_code == 200
    tokens = login_res.json()

    # Sleep cleanly past 1s boundary so JWT integer iat < tokens_valid_after timestamp
    time.sleep(1.1)
    chg = client.put(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
        json={"current_password": "InitialStrong@99", "new_password": "RotatedStrong@100"},
    )
    assert chg.status_code == 200

    refresh_attempt = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_attempt.status_code == 401


def test_structured_logging_redacts_otp_passwords_and_jwt():
    """Log formatter and filter never emit OTPs, bearer JWTs, or password fields."""
    sample = 'Authorization="Bearer eyJhbGc.abc.xyz" OTP is 492817 password="SecretPassword123"'
    scrubbed = redact_sensitive_text(sample)
    assert "492817" not in scrubbed
    assert "eyJhbGc.abc.xyz" not in scrubbed
    assert "SecretPassword123" not in scrubbed
    assert "[REDACTED_OTP]" in scrubbed
    assert "[REDACTED_TOKEN]" in scrubbed

    formatter = JsonFormatter()
    rec = logging.LogRecord("test", logging.INFO, __file__, 1, sample, (), None)
    formatted = formatter.format(rec)
    assert "492817" not in formatted
    assert "SecretPassword123" not in formatted


def test_stream_token_atomic_single_use_consume():
    """SSE stream tokens validate strictly once and reject replay or malformed prefixes."""
    tok = bc_module.create_stream_token(user_id=7, organization_id=2, role="DELIVERY_AGENT")
    assert tok.startswith("st_")
    consumed = bc_module.verify_and_consume_stream_token(tok)
    assert consumed is not None and consumed["user_id"] == 7
    assert bc_module.verify_and_consume_stream_token(tok) is None
    assert bc_module.verify_and_consume_stream_token("invalid_prefix") is None


def test_simulation_blocked_when_disabled_and_secret_scanner_passes(client, db_session, monkeypatch):
    """Simulated dispatch returns 403 when disabled, and repo secret scanner detects zero leaks."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "SIMULATED_GPS_ALLOWED", False)

    cust = db_session.query(User).filter(User.role == UserRole.CUSTOMER).first()
    tok = create_access_token(cust.id, cust.role.value)
    res = client.post(
        "/api/v1/tn-companies/simulate-dispatch",
        headers={"Authorization": f"Bearer {tok}"},
        json={
            "source_company_id": 1,
            "destination_company_id": 2,
            "vehicle_type": "VAN",
            "cargo_weight_kg": 100,
        },
    )
    assert res.status_code == 403

    repo_root = Path(__file__).resolve().parents[3]
    scan_res = subprocess.run(
        [sys.executable, str(repo_root / "backend" / "scripts" / "secret_scan.py")],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert scan_res.returncode == 0, scan_res.stdout + scan_res.stderr


def test_init_production_db_never_seeds_demo_accounts(db_session, monkeypatch):
    """Production DB init never injects shared demo password accounts."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "FIRST_SUPERADMIN_PASSWORD", "Logi@123")
    before_orgs = db_session.query(Organization).count()
    init_production_db(db_session)
    assert db_session.query(Organization).count() >= before_orgs
    assert db_session.query(User).filter(User.email == "demo@example.com").first() is None
