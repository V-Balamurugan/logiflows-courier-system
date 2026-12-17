"""Cloud integration adapters for Firebase Admin, Auth, Realtime GPS, and Cloud Messaging."""
from app.integrations.firebase_admin import (
    get_firebase_app,
    get_firebase_status,
    is_firebase_ready,
    reset_firebase_app_for_tests,
)

__all__ = [
    "get_firebase_app",
    "get_firebase_status",
    "is_firebase_ready",
    "reset_firebase_app_for_tests",
]
