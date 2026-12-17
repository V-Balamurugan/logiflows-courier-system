"""Firebase Realtime Database Live GPS Synchronization & PostgreSQL Session ACL (Phase 19.4)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Callable, Dict, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.integrations.firebase_admin import get_firebase_app
from app.models.enums import ParcelStatus, RouteStatus, UserRole
from app.models.firebase import FirebaseTrackingSession
from app.models.parcel import Parcel
from app.models.route import DeliveryRoute, RouteStop
from app.models.user import User
from app.services.routing.base import validate_lat_lng

logger = logging.getLogger(__name__)

# Test-only injectable RTDB hook: fn(op: "set" | "update" | "delete", path: str, payload: dict | None)
_test_rtdb_sink: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None


def set_test_rtdb_sink(fn: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]]) -> None:
    """Register a deterministic RTDB write recorder inside isolated pytest suites only."""
    global _test_rtdb_sink
    if (settings.ENVIRONMENT or "").strip().lower() != "test":
        raise RuntimeError("RTDB test sink hook is strictly restricted to ENVIRONMENT=test.")
    _test_rtdb_sink = fn


def _has_admin_credentials() -> bool:
    import os

    cred_file = (settings.FIREBASE_CREDENTIALS_FILE or settings.FIREBASE_CREDENTIALS_PATH or "").strip()
    return bool(
        settings.FIREBASE_CREDENTIALS_JSON
        or (cred_file and os.path.exists(cred_file))
        or (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") and os.path.exists(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]))
        or settings.FIREBASE_DATABASE_EMULATOR_HOST
    )


def _write_rtdb(op: str, path: str, payload: Optional[Dict[str, Any]] = None) -> bool:
    """Execute a fail-safe write to Firebase Realtime Database without compromising PostgreSQL transactions."""
    if _test_rtdb_sink is not None and (settings.ENVIRONMENT or "").strip().lower() == "test":
        _test_rtdb_sink(op, path, payload)
        return True

    if not settings.FIREBASE_REALTIME_GPS_ENABLED or not settings.FIREBASE_DATABASE_URL:
        return False

    if _has_admin_credentials():
        app = get_firebase_app()
        if app is None:
            return False
        try:
            from firebase_admin import db as fb_rtdb

            ref = fb_rtdb.reference(path, app=app, url=settings.FIREBASE_DATABASE_URL)
            if op == "set":
                ref.set(payload)
            elif op == "update" and payload is not None:
                ref.update(payload)
            elif op == "delete":
                ref.delete()
            return True
        except Exception as exc:
            logger.warning("Firebase RTDB sync skipped/failed at path=%s: %s", path, type(exc).__name__)
            return False

    # Non-production REST sync fallback when RTDB URL is configured without service-account JSON
    if settings.is_production:
        return False
    try:
        import httpx

        base_url = settings.FIREBASE_DATABASE_URL.rstrip("/")
        clean_path = "/" + path.strip("/")
        url = f"{base_url}{clean_path}.json"
        if op == "set":
            resp = httpx.put(url, json=payload, timeout=5.0)
        elif op == "update" and payload is not None:
            resp = httpx.patch(url, json=payload, timeout=5.0)
        elif op == "delete":
            resp = httpx.delete(url, timeout=5.0)
        else:
            return False
        if 200 <= resp.status_code < 300:
            return True
        logger.warning("Firebase RTDB REST sync returned status=%s at path=%s", resp.status_code, path)
        return False
    except Exception as exc:
        logger.warning("Firebase RTDB REST sync failed at path=%s: %s", path, type(exc).__name__)
        return False


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class FirebaseRealtimeTrackingService:
    """
    Coordinates PostgreSQL-authoritative tracking sessions with Firebase Realtime Database views.
    PostgreSQL remains authoritative for route, assignment, custody, and session validity.
    """

    @staticmethod
    def start_or_get_session(
        db: Session,
        *,
        actor: User,
        route: DeliveryRoute,
        tracking_number: Optional[str] = None,
        is_simulated: bool = False,
        ttl_hours: int = 12,
    ) -> FirebaseTrackingSession:
        if is_simulated and not settings.simulated_gps_permitted:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Simulated GPS sessions are disabled in this environment.",
            )
        if route.status not in (RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Cannot start live GPS session for route in '{route.status.value}' status.",
            )
        if actor.role == UserRole.DELIVERY_AGENT and route.driver_id != actor.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Delivery agents can only start live tracking for their own assigned route.",
            )
        if actor.role in {UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER} and route.organization_id != actor.organization_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization tracking denied.")

        now = datetime.now(timezone.utc)
        existing = (
            db.query(FirebaseTrackingSession)
            .filter(
                FirebaseTrackingSession.route_id == route.id,
                FirebaseTrackingSession.status == "ACTIVE",
                FirebaseTrackingSession.expires_at > now,
            )
            .order_by(FirebaseTrackingSession.id.desc())
            .first()
        )
        if existing:
            return existing

        parcel: Optional[Parcel] = None
        if tracking_number:
            parcel = (
                db.query(Parcel)
                .filter(Parcel.tracking_number == tracking_number.strip().upper())
                .first()
            )
        elif route.id:
            stop = (
                db.query(RouteStop)
                .filter(RouteStop.route_id == route.id, RouteStop.parcel_id.isnot(None))
                .order_by(RouteStop.sequence_order.asc())
                .first()
            )
            if stop and stop.parcel_id:
                parcel = db.query(Parcel).filter(Parcel.id == stop.parcel_id).first()

        customer_user: Optional[User] = None
        if parcel and parcel.customer_id:
            customer_user = db.query(User).filter(User.id == parcel.customer_id).first()

        agent_user = db.query(User).filter(User.id == (route.driver_id or actor.id)).first()
        session_key = f"sess_{route.id}_{uuid.uuid4().hex[:12]}"
        rtdb_path = f"active_tracking/{route.organization_id}/{session_key}"
        expires_at = now + timedelta(hours=max(1, min(ttl_hours, 24)))
        interval_s = max(5, int(settings.GPS_UPDATE_INTERVAL_SECONDS or 30))

        row = FirebaseTrackingSession(
            session_key=session_key,
            organization_id=route.organization_id,
            route_id=route.id,
            parcel_id=parcel.id if parcel else None,
            tracking_number=parcel.tracking_number if parcel else None,
            agent_user_id=agent_user.id if agent_user else actor.id,
            firebase_agent_uid=agent_user.firebase_uid if agent_user else None,
            customer_user_id=customer_user.id if customer_user else None,
            firebase_customer_uid=customer_user.firebase_uid if customer_user else None,
            status="ACTIVE",
            rtdb_path=rtdb_path,
            update_interval_seconds=interval_s,
            is_simulated=bool(is_simulated),
            expires_at=expires_at,
            created_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        acl_payload: Dict[str, Any] = {
            "organization_id": row.organization_id,
            "route_id": row.route_id,
            "status": "ACTIVE",
            "expires_at_ms": int(expires_at.timestamp() * 1000),
            "readers": {},
            "writers": {},
        }
        if row.firebase_agent_uid:
            acl_payload["writers"][row.firebase_agent_uid] = True
            acl_payload["readers"][row.firebase_agent_uid] = True
        if row.firebase_customer_uid:
            acl_payload["readers"][row.firebase_customer_uid] = True

        _write_rtdb("set", f"tracking_acl/{session_key}", acl_payload)
        _write_rtdb(
            "set",
            rtdb_path,
            {
                "session_key": session_key,
                "organization_id": row.organization_id,
                "route_id": row.route_id,
                "tracking_number": row.tracking_number,
                "agent_uid": row.firebase_agent_uid,
                "status": "ACTIVE",
                "is_simulated": bool(row.is_simulated),
                "update_interval_seconds": interval_s,
                "expires_at": expires_at.isoformat(),
            },
        )
        return row

    @staticmethod
    def publish_gps_ping(
        db: Session,
        *,
        route: DeliveryRoute,
        actor: User,
        latitude: float,
        longitude: float,
        accuracy_meters: Optional[float] = None,
        heading: Optional[float] = None,
        speed_kmh: Optional[float] = None,
        is_simulated: bool = False,
        recorded_at: Optional[datetime] = None,
    ) -> Optional[FirebaseTrackingSession]:
        """Validate GPS ping and publish to Firebase RTDB only for an active, authorized session."""
        if is_simulated and not settings.simulated_gps_permitted:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Simulated GPS coordinates are rejected in production.",
            )
        validate_lat_lng(latitude, longitude, "Live GPS ping")
        now = _to_utc(recorded_at) or datetime.now(timezone.utc)

        if actor.role == UserRole.DELIVERY_AGENT and route.driver_id != actor.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot publish GPS for another agent.")

        session = (
            db.query(FirebaseTrackingSession)
            .filter(
                FirebaseTrackingSession.route_id == route.id,
                FirebaseTrackingSession.status == "ACTIVE",
            )
            .order_by(FirebaseTrackingSession.id.desc())
            .first()
        )
        if session is None:
            return None

        exp = _to_utc(session.expires_at)
        if exp is not None and exp < now:
            session.status = "EXPIRED"
            session.ended_at = now
            db.commit()
            _write_rtdb("update", session.rtdb_path, {"status": "EXPIRED"})
            _write_rtdb("delete", f"tracking_acl/{session.session_key}")
            return session

        session.last_ping_at = now
        session.last_latitude = float(latitude)
        session.last_longitude = float(longitude)
        session.last_accuracy_m = float(accuracy_meters) if accuracy_meters is not None else None
        if is_simulated:
            session.is_simulated = True
        db.commit()

        _write_rtdb(
            "update",
            session.rtdb_path,
            {
                "latitude": round(float(latitude), 6),
                "longitude": round(float(longitude), 6),
                "accuracy": float(accuracy_meters) if accuracy_meters is not None else None,
                "heading": float(heading) if heading is not None else None,
                "speed_kmh": float(speed_kmh) if speed_kmh is not None else None,
                "timestamp": now.isoformat(),
                "timestamp_ms": int(now.timestamp() * 1000),
                "status": "ACTIVE",
                "is_simulated": bool(session.is_simulated or is_simulated),
            },
        )
        return session

    @staticmethod
    def end_sessions_for_route(db: Session, *, route_id: int, reason: str = "ENDED") -> int:
        now = datetime.now(timezone.utc)
        active = (
            db.query(FirebaseTrackingSession)
            .filter(
                FirebaseTrackingSession.route_id == route_id,
                FirebaseTrackingSession.status == "ACTIVE",
            )
            .all()
        )
        for sess in active:
            sess.status = reason
            sess.ended_at = now
            _write_rtdb("update", sess.rtdb_path, {"status": reason, "ended_at": now.isoformat()})
            _write_rtdb("delete", f"tracking_acl/{sess.session_key}")
        if active:
            db.commit()
        return len(active)

    @staticmethod
    def get_authorized_subscription_view(
        db: Session,
        *,
        current_user: User,
        tracking_number: str,
    ) -> Dict[str, Any]:
        """
        Return sanitized Firebase RTDB subscription metadata ONLY if current_user is authorized
        (parcel owner customer, assigned agent, or same-organization staff / SUPER_ADMIN).
        """
        clean_tn = tracking_number.strip().upper()
        parcel = db.query(Parcel).filter(Parcel.tracking_number == clean_tn).first()
        if not parcel:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel tracking number not found.")

        if current_user.role == UserRole.CUSTOMER:
            if parcel.customer_id != current_user.id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to subscribe to this parcel.")
        elif current_user.role != UserRole.SUPER_ADMIN:
            owner_orgs = {parcel.booking_organization_id, parcel.current_owner_organization_id}
            if current_user.organization_id not in owner_orgs:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-organization live GPS access denied.")

        if parcel.delivery_status in {ParcelStatus.DELIVERED, ParcelStatus.CANCELLED, ParcelStatus.RETURNED_TO_SENDER}:
            return {
                "tracking_number": clean_tn,
                "active": False,
                "status": "COMPLETED",
                "reason": "Parcel lifecycle completed; live GPS access automatically revoked.",
            }

        now = datetime.now(timezone.utc)
        stops = (
            db.query(RouteStop)
            .filter(RouteStop.parcel_id == parcel.id, RouteStop.is_active == True)
            .all()
        )
        route_ids = [s.route_id for s in stops]
        q = db.query(FirebaseTrackingSession).filter(FirebaseTrackingSession.status == "ACTIVE")
        if route_ids:
            q = q.filter(
                or_(
                    FirebaseTrackingSession.route_id.in_(route_ids),
                    FirebaseTrackingSession.tracking_number == clean_tn,
                )
            )
        else:
            q = q.filter(FirebaseTrackingSession.tracking_number == clean_tn)
        sess = q.order_by(FirebaseTrackingSession.id.desc()).first()

        if sess is None or (_to_utc(sess.expires_at) and _to_utc(sess.expires_at) < now):  # type: ignore[operator]
            return {
                "tracking_number": clean_tn,
                "active": False,
                "status": "NO_ACTIVE_SESSION",
                "fallback_sse_url": f"/api/v1/tracking/live/{clean_tn}",
            }

        if current_user.role == UserRole.DELIVERY_AGENT and sess.agent_user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Delivery agents cannot inspect sibling routes.")

        stale_s = int(settings.STALE_GPS_THRESHOLD_SECONDS or 120)
        last_ping = _to_utc(sess.last_ping_at)
        is_stale = bool(last_ping and (now - last_ping).total_seconds() > stale_s)

        return {
            "tracking_number": clean_tn,
            "active": True,
            "session_key": sess.session_key,
            "rtdb_path": sess.rtdb_path,
            "firebase_realtime_enabled": bool(settings.FIREBASE_REALTIME_GPS_ENABLED),
            "update_interval_seconds": sess.update_interval_seconds,
            "is_simulated": bool(sess.is_simulated),
            "is_stale": is_stale,
            "last_ping_at": last_ping.isoformat() if last_ping else None,
            "last_latitude": sess.last_latitude,
            "last_longitude": sess.last_longitude,
            "last_accuracy_m": sess.last_accuracy_m,
            "expires_at": _to_utc(sess.expires_at).isoformat() if sess.expires_at else None,
            "fallback_sse_url": f"/api/v1/tracking/live/{clean_tn}",
        }
