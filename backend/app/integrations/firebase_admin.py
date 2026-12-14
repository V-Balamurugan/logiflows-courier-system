"""Thread-safe Firebase Admin SDK lifecycle initializer for Cloud Run, local dev, and Firebase Emulators."""
from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Dict, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

_init_lock = threading.Lock()
_cached_app: Any = None


def reset_firebase_app_for_tests() -> None:
    """Reset module-level Firebase app reference during isolated test runs."""
    global _cached_app
    with _init_lock:
        _cached_app = None


def _propagate_emulator_env() -> None:
    if settings.FIREBASE_AUTH_EMULATOR_HOST:
        os.environ["FIREBASE_AUTH_EMULATOR_HOST"] = settings.FIREBASE_AUTH_EMULATOR_HOST
    if settings.FIREBASE_DATABASE_EMULATOR_HOST:
        os.environ["FIREBASE_DATABASE_EMULATOR_HOST"] = settings.FIREBASE_DATABASE_EMULATOR_HOST


def get_firebase_app() -> Optional[Any]:
    """
    Lazily initialize and return the default firebase_admin App instance when enabled.
    Returns None cleanly when FIREBASE_ENABLED is False or no credentials/emulator are configured
    in non-production environments. Never prints or logs secret key material.
    """
    global _cached_app
    if not settings.FIREBASE_ENABLED:
        return None
    if _cached_app is not None:
        return _cached_app

    with _init_lock:
        if _cached_app is not None:
            return _cached_app

        try:
            import firebase_admin
            from firebase_admin import credentials
        except ImportError:
            logger.warning("firebase-admin package is not installed; Firebase Admin SDK unavailable.")
            return None

        _propagate_emulator_env()

        if firebase_admin._apps:
            _cached_app = firebase_admin.get_app()
            return _cached_app

        options: Dict[str, Any] = {}
        if settings.FIREBASE_PROJECT_ID:
            options["projectId"] = settings.FIREBASE_PROJECT_ID
        if settings.FIREBASE_DATABASE_URL:
            options["databaseURL"] = settings.FIREBASE_DATABASE_URL
        if settings.FIREBASE_STORAGE_BUCKET:
            options["storageBucket"] = settings.FIREBASE_STORAGE_BUCKET

        cred = None
        cred_file = (settings.FIREBASE_CREDENTIALS_FILE or settings.FIREBASE_CREDENTIALS_PATH or "").strip()
        if settings.FIREBASE_CREDENTIALS_JSON:
            parsed = json.loads(settings.FIREBASE_CREDENTIALS_JSON)
            cred = credentials.Certificate(parsed)
        elif cred_file and os.path.exists(cred_file):
            cred = credentials.Certificate(cred_file)
        elif os.getenv("GOOGLE_APPLICATION_CREDENTIALS") and os.path.exists(
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
        ):
            cred = credentials.ApplicationDefault()

        if cred is not None:
            _cached_app = firebase_admin.initialize_app(cred, options=options or None)
        elif settings.FIREBASE_AUTH_EMULATOR_HOST or settings.FIREBASE_DATABASE_EMULATOR_HOST:
            # Firebase Emulator accepts projectId options without private certificate
            _cached_app = firebase_admin.initialize_app(options=options or {"projectId": settings.FIREBASE_PROJECT_ID or "demo-logiflows"})
        elif not settings.is_production and settings.FIREBASE_PROJECT_ID:
            # Verify-ID-Token uses Google public JWK certs with projectId when verifying tokens
            _cached_app = firebase_admin.initialize_app(options=options)
        else:
            logger.warning("FIREBASE_ENABLED=true but credentials could not be initialized cleanly.")
            return None

        return _cached_app


def is_firebase_ready() -> bool:
    return get_firebase_app() is not None


def get_firebase_status() -> Dict[str, Any]:
    """Return non-sensitive Firebase integration telemetry for health endpoints."""
    return {
        "firebase_enabled": bool(settings.FIREBASE_ENABLED),
        "auth_provider": (settings.AUTH_PROVIDER or "jwt").strip().lower(),
        "project_id": settings.FIREBASE_PROJECT_ID or None,
        "realtime_gps_enabled": bool(settings.FIREBASE_REALTIME_GPS_ENABLED),
        "push_enabled": bool(settings.FIREBASE_PUSH_ENABLED),
        "storage_enabled": bool(settings.FIREBASE_STORAGE_ENABLED),
        "emulator_auth": bool(settings.FIREBASE_AUTH_EMULATOR_HOST),
        "emulator_rtdb": bool(settings.FIREBASE_DATABASE_EMULATOR_HOST),
        "sdk_initialized": is_firebase_ready(),
    }
