"""Regression tests for Vercel CORS preflight/origin handling and Firebase Admin production token verification."""
from __future__ import annotations

from types import SimpleNamespace
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.integrations.firebase_admin import get_firebase_app, reset_firebase_app_for_tests
from app.main import create_application


def test_vercel_production_and_preview_cors_allowed_while_evil_origin_blocked():
    cfg = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="x" * 48,
        DATABASE_URL="postgresql+psycopg://user:pass@ep-demo-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require",
        AUTH_PROVIDER="hybrid",
        FIREBASE_ENABLED=True,
        FIREBASE_PROJECT_ID="logflows-73798",
        FIREBASE_DATABASE_URL="https://logflows-73798-default-rtdb.asia-southeast1.firebasedatabase.app",
    )
    app = create_application(runtime_settings=cfg)
    client = TestClient(app)

    for ok_origin in (
        "https://logiflows-courier-system.vercel.app",
        "https://logiflows-git-feature-demo-team.vercel.app",
    ):
        resp = client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": ok_origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == ok_origin
        assert resp.headers.get("access-control-allow-credentials") == "true"

    bad = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://evil-phishing.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert bad.status_code == 400
    assert "access-control-allow-origin" not in {k.lower() for k in bad.headers}


def test_firebase_admin_initializes_with_project_id_in_production_without_service_account(monkeypatch):
    reset_firebase_app_for_tests()
    import app.integrations.firebase_admin as fa_mod

    fake_app = SimpleNamespace(name="default", project_id="logflows-73798")
    init_calls = []

    fake_firebase_admin = SimpleNamespace(
        _apps={},
        get_app=lambda: fake_app,
        initialize_app=lambda *args, **kwargs: (init_calls.append(kwargs) or fake_app),
        credentials=SimpleNamespace(),
    )
    monkeypatch.setattr(fa_mod.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_ENABLED", True)
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_PROJECT_ID", "logflows-73798")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_CREDENTIALS_JSON", "")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_CREDENTIALS_FILE", "")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_CREDENTIALS_PATH", "")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_AUTH_EMULATOR_HOST", "")
    monkeypatch.setattr(fa_mod.settings, "FIREBASE_DATABASE_EMULATOR_HOST", "")

    import sys
    orig_mod = sys.modules.get("firebase_admin")
    orig_creds = sys.modules.get("firebase_admin.credentials")
    sys.modules["firebase_admin"] = fake_firebase_admin
    sys.modules["firebase_admin.credentials"] = fake_firebase_admin.credentials
    try:
        app_inst = get_firebase_app()
        assert app_inst is fake_app
        assert len(init_calls) == 1
        assert init_calls[0]["options"]["projectId"] == "logflows-73798"
    finally:
        reset_firebase_app_for_tests()
        if orig_mod is not None:
            sys.modules["firebase_admin"] = orig_mod
        else:
            sys.modules.pop("firebase_admin", None)
        if orig_creds is not None:
            sys.modules["firebase_admin.credentials"] = orig_creds
        else:
            sys.modules.pop("firebase_admin.credentials", None)
