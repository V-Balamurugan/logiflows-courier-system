"""Real-time event broadcasting service with Redis Pub/Sub backend and in-memory queue fallback.

Powers Server-Sent Events (SSE) for both route-specific feeds and tenant/branch fleet streams.
Includes secure 60-second single-use stream tokens for EventSource clients without Authorization headers.
"""
import asyncio
from datetime import datetime, timezone
import json
import logging
import secrets
import time
from typing import Any, Dict, List, Optional, Set

from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    import redis as sync_redis
    import redis.asyncio as aioredis
except ImportError:
    sync_redis = None
    aioredis = None

# Stream Token Expiration
STREAM_TOKEN_TTL_SECONDS = 60
_in_memory_stream_tokens: Dict[str, Dict[str, Any]] = {}
_sync_redis_client: Optional[Any] = None


def _get_sync_redis_for_tokens():
    global _sync_redis_client
    if _sync_redis_client is None and settings.REDIS_URL and sync_redis is not None:
        try:
            _sync_redis_client = sync_redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.5)
        except Exception as e:
            logger.debug("Redis unavailable for stream tokens: %s", e)
            _sync_redis_client = None
    return _sync_redis_client


def create_stream_token(
    user_id: int,
    organization_id: int,
    role: str,
    branch_id: Optional[int] = None,
) -> str:
    """Generate a single-use cryptographically random token valid for 60 seconds."""
    token = f"st_{secrets.token_urlsafe(32)}"
    now = time.time()
    payload = {
        "user_id": user_id,
        "organization_id": organization_id,
        "role": role,
        "branch_id": branch_id,
        "expires_at": now + STREAM_TOKEN_TTL_SECONDS,
    }
    rc = _get_sync_redis_for_tokens()
    if rc:
        try:
            rc.set(f"logiflows:stream_token:{token}", json.dumps(payload), ex=STREAM_TOKEN_TTL_SECONDS)
            return token
        except Exception as e:
            logger.debug("Falling back to in-memory stream token: %s", e)
    _in_memory_stream_tokens[token] = payload
    return token


def verify_and_consume_stream_token(token: str) -> Optional[Dict[str, Any]]:
    """Validate and atomically consume single-use stream token."""
    if not token or not token.startswith("st_"):
        return None

    now = time.time()
    rc = _get_sync_redis_for_tokens()
    if rc:
        try:
            raw = rc.getdel(f"logiflows:stream_token:{token}")
            if raw:
                payload = json.loads(raw)
                if payload.get("expires_at", 0) >= now:
                    return payload
                return None
        except Exception:
            pass

    # Clean expired local tokens lazily
    for k in list(_in_memory_stream_tokens.keys()):
        if _in_memory_stream_tokens[k].get("expires_at", 0) < now:
            _in_memory_stream_tokens.pop(k, None)

    payload = _in_memory_stream_tokens.pop(token, None)
    if not payload:
        return None

    if payload.get("expires_at", 0) < now:
        return None

    return payload


class MilestoneBroadcaster:
    """
    Pub/Sub broadcaster for real-time shipment milestone updates.
    Powers Server-Sent Events (SSE) streaming across instances via Redis Pub/Sub
    with bounded slow-client queues and in-memory fallback.
    """

    def __init__(self, max_queue_size: int = 200):
        self._subscribers: Dict[str, Set[asyncio.Queue]] = {}
        self._max_queue_size = max_queue_size

    def subscribe(self, tracking_number: str) -> asyncio.Queue:
        clean_tn = tracking_number.strip().upper()
        q: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue_size)
        if clean_tn not in self._subscribers:
            self._subscribers[clean_tn] = set()
        self._subscribers[clean_tn].add(q)
        return q

    def unsubscribe(self, tracking_number: str, q: asyncio.Queue) -> None:
        clean_tn = tracking_number.strip().upper()
        if clean_tn in self._subscribers:
            self._subscribers[clean_tn].discard(q)
            if not self._subscribers[clean_tn]:
                del self._subscribers[clean_tn]

    def deliver_local(self, tracking_number: str, data: Dict[str, Any]) -> None:
        clean_tn = tracking_number.strip().upper()
        if clean_tn in self._subscribers:
            for q in list(self._subscribers[clean_tn]):
                if q.full():
                    try:
                        q.get_nowait()
                    except Exception:
                        pass
                try:
                    q.put_nowait(data)
                except Exception:
                    pass

    def broadcast(self, tracking_number: str, data: Dict[str, Any]) -> None:
        clean_tn = tracking_number.strip().upper()
        self.deliver_local(clean_tn, data)
        if settings.REDIS_URL:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(route_event_broadcaster._publish_redis_tracking(clean_tn, data))
            except Exception:
                pass


milestone_broadcaster = MilestoneBroadcaster()


class RouteEventBroadcaster:
    """
    High-availability pub/sub broadcaster for real-time route lifecycle domain events:
    ROUTE_DISPATCHED, DRIVER_ASSIGNED, ROUTE_STARTED, STOP_COMPLETED,
    DELIVERY_FAILED, ETA_CHANGED, ROUTE_DELAYED, ROUTE_REOPTIMIZED, DRIVER_LOCATION, ALERT.

    Supports:
    - Route-specific subscriptions (`subscribe(route_id)`)
    - Fleet-level subscriptions scoped by organization and optional branch (`subscribe_fleet(org_id)`)
    - Redis Pub/Sub integration with in-memory fallback.
    """

    def __init__(self, max_queue_size: int = 200):
        self._route_subscribers: Dict[str, Set[asyncio.Queue]] = {}
        self._fleet_subscribers: Dict[int, Set[asyncio.Queue]] = {}
        self._user_subscribers: Dict[int, Set[asyncio.Queue]] = {}
        self._all_events_subscribers: Set[asyncio.Queue] = set()
        self._redis: Optional[Any] = None
        self._max_queue_size = max_queue_size
        self._active_stream_count = 0

    @staticmethod
    def _safe_enqueue(q: asyncio.Queue, payload: Dict[str, Any]) -> None:
        if q.full():
            try:
                q.get_nowait()
            except Exception:
                pass
        try:
            q.put_nowait(payload)
        except Exception:
            pass

    @property
    def active_connections(self) -> int:
        total = (
            sum(len(s) for s in self._route_subscribers.values())
            + sum(len(s) for s in self._fleet_subscribers.values())
            + sum(len(s) for s in self._user_subscribers.values())
            + len(self._all_events_subscribers)
            + sum(len(s) for s in milestone_broadcaster._subscribers.values())
        )
        return int(total)

    async def get_redis_client(self):
        if self._redis is None and settings.REDIS_URL and aioredis:
            try:
                self._redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            except Exception as e:
                logger.warning("Failed to connect to Redis URL %s: %s", settings.REDIS_URL, e)
                self._redis = None
        return self._redis

    def subscribe(self, route_id_or_code: str) -> asyncio.Queue:
        key = str(route_id_or_code).strip().upper()
        q: asyncio.Queue = asyncio.Queue()
        if key not in self._route_subscribers:
            self._route_subscribers[key] = set()
        self._route_subscribers[key].add(q)
        return q

    def unsubscribe(self, route_id_or_code: str, q: asyncio.Queue) -> None:
        key = str(route_id_or_code).strip().upper()
        if key in self._route_subscribers:
            self._route_subscribers[key].discard(q)
            if not self._route_subscribers[key]:
                del self._route_subscribers[key]

    def subscribe_fleet(self, organization_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue_size)
        if organization_id not in self._fleet_subscribers:
            self._fleet_subscribers[organization_id] = set()
        self._fleet_subscribers[organization_id].add(q)
        return q

    def subscribe_user(self, user_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue_size)
        if user_id not in self._user_subscribers:
            self._user_subscribers[user_id] = set()
        self._user_subscribers[user_id].add(q)
        return q

    def unsubscribe_user(self, user_id: int, q: asyncio.Queue) -> None:
        if user_id in self._user_subscribers:
            self._user_subscribers[user_id].discard(q)
            if not self._user_subscribers[user_id]:
                del self._user_subscribers[user_id]

    def broadcast_user(self, user_id: int, event_type: str, data: Dict[str, Any], sequence_id: Optional[int] = None) -> None:
        payload = {
            "event_type": event_type,
            "type": event_type,
            "sequence_id": sequence_id,
            "target_user_id": user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        if user_id in self._user_subscribers:
            for q in list(self._user_subscribers[user_id]):
                try:
                    q.put_nowait(payload)
                except Exception:
                    pass
        if settings.REDIS_URL:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self._publish_redis_user(user_id, payload))
            except Exception:
                pass

    async def _publish_redis_user(self, user_id: int, payload: Dict[str, Any]):
        try:
            r = await self.get_redis_client()
            if r:
                await r.publish(f"logiflows:events:user:{user_id}", json.dumps(payload))
        except Exception as e:
            logger.debug("Redis user publish failed: %s", e)

    def unsubscribe_fleet(self, organization_id: int, q: asyncio.Queue) -> None:
        if organization_id in self._fleet_subscribers:
            self._fleet_subscribers[organization_id].discard(q)
            if not self._fleet_subscribers[organization_id]:
                del self._fleet_subscribers[organization_id]

    def subscribe_all(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._all_events_subscribers.add(q)
        return q

    def unsubscribe_all(self, q: asyncio.Queue) -> None:
        self._all_events_subscribers.discard(q)

    def broadcast(
        self,
        route_id_or_code: str,
        event_type: str,
        data: Dict[str, Any],
        organization_id: Optional[int] = None,
    ) -> None:
        """Broadcast route event locally and across Redis channel post-commit."""
        key = str(route_id_or_code).strip().upper()
        payload = {
            "event_type": event_type,
            "route_id": data.get("route_id"),
            "route_code": data.get("route_code"),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }

        # 1. Route-specific local subscribers
        if key in self._route_subscribers:
            for q in list(self._route_subscribers[key]):
                try:
                    q.put_nowait(payload)
                except Exception:
                    pass

        # 2. Fleet-level local subscribers
        org_id = organization_id or data.get("organization_id")
        if org_id and org_id in self._fleet_subscribers:
            for q in list(self._fleet_subscribers[org_id]):
                try:
                    q.put_nowait(payload)
                except Exception:
                    pass

        # 3. Global debug / monitor subscribers
        for q in list(self._all_events_subscribers):
            try:
                q.put_nowait(payload)
            except Exception:
                pass

        # 4. Asynchronously broadcast to Redis if connected
        if settings.REDIS_URL:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self._publish_redis(org_id, key, payload))
            except Exception:
                pass

    def broadcast_fleet(
        self,
        organization_id: int,
        event_type: str,
        data: Dict[str, Any],
        sequence_id: Optional[int] = None,
    ) -> None:
        """Broadcast an organization-scoped fleet event (e.g. driver GPS, alert)."""
        payload = {
            "event_type": event_type,
            "type": event_type,
            "sequence_id": sequence_id,
            "organization_id": organization_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        if organization_id in self._fleet_subscribers:
            for q in list(self._fleet_subscribers[organization_id]):
                self._safe_enqueue(q, payload)

        for q in list(self._all_events_subscribers):
            self._safe_enqueue(q, payload)

        if settings.REDIS_URL:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    loop.create_task(self._publish_redis(organization_id, None, payload))
            except Exception:
                pass

    async def _publish_redis_tracking(self, clean_tn: str, payload: Dict[str, Any]):
        try:
            r = await self.get_redis_client()
            if r:
                await r.publish(f"logiflows:events:tracking:{clean_tn}", json.dumps(payload))
        except Exception as e:
            logger.debug("Redis tracking publish failed: %s", e)

    async def _publish_redis(self, org_id: Optional[int], route_key: Optional[str], payload: Dict[str, Any]):
        try:
            r = await self.get_redis_client()
            if r:
                msg = json.dumps(payload)
                if org_id:
                    await r.publish(f"logiflows:events:fleet:{org_id}", msg)
                if route_key:
                    await r.publish(f"logiflows:events:route:{route_key}", msg)
        except Exception as e:
            logger.debug("Redis publish failed: %s", e)

    def _deliver_local_fleet_or_route(self, channel: str, msg_raw: str) -> None:
        try:
            payload = json.loads(msg_raw)
        except Exception:
            return
        if channel.startswith("logiflows:events:user:"):
            try:
                uid = int(channel.rsplit(":", 1)[1])
            except ValueError:
                return
            for q in list(self._user_subscribers.get(uid, ())):
                try:
                    q.put_nowait(payload)
                except Exception:
                    pass
        elif channel.startswith("logiflows:events:fleet:"):
            try:
                oid = int(channel.rsplit(":", 1)[1])
            except ValueError:
                return
            for q in list(self._fleet_subscribers.get(oid, ())):
                try:
                    q.put_nowait(payload)
                except Exception:
                    pass
        elif channel.startswith("logiflows:events:route:"):
            rkey = channel.rsplit(":", 1)[1].strip().upper()
            for q in list(self._route_subscribers.get(rkey, ())):
                self._safe_enqueue(q, payload)
        elif channel.startswith("logiflows:events:tracking:"):
            tn_key = channel.rsplit(":", 1)[1].strip().upper()
            milestone_broadcaster.deliver_local(tn_key, payload)

    async def start_redis_listener(self, stop_event: asyncio.Event) -> None:
        """Subscribe across instances via Redis Pub/Sub so SSE feeds stay synchronized."""
        if not settings.REDIS_URL or not aioredis:
            return
        while not stop_event.is_set():
            pubsub = None
            try:
                r = await self.get_redis_client()
                if not r:
                    await asyncio.sleep(2.0)
                    continue
                pubsub = r.pubsub()
                await pubsub.psubscribe(
                    "logiflows:events:user:*",
                    "logiflows:events:fleet:*",
                    "logiflows:events:route:*",
                    "logiflows:events:tracking:*",
                )
                while not stop_event.is_set():
                    message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                    if message and message.get("type") == "pmessage":
                        self._deliver_local_fleet_or_route(str(message.get("channel", "")), str(message.get("data", "")))
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("Redis SSE listener reconnect after error: %s", e)
                await asyncio.sleep(2.0)
            finally:
                if pubsub is not None:
                    try:
                        await pubsub.close()
                    except Exception:
                        pass


route_event_broadcaster = RouteEventBroadcaster()


def broadcast_fleet(organization_id: int, event_type: str, data: Dict[str, Any]) -> None:
    """Convenience helper to broadcast fleet events across organization."""
    route_event_broadcaster.broadcast_fleet(organization_id, event_type, data)


def format_sse_frame(payload: Dict[str, Any], event_name: Optional[str] = None) -> str:
    """Format an SSE wire frame including sequence ID for Last-Event-ID reconnection."""
    lines: List[str] = []
    seq = payload.get("sequence_id") or payload.get("event_id")
    if seq is not None:
        lines.append(f"id: {seq}")
    if event_name:
        lines.append(f"event: {event_name}")
    lines.append(f"data: {json.dumps(payload)}")
    return "\n".join(lines) + "\n\n"


def replay_outbox_events_since(
    last_event_id: Optional[str],
    *,
    tracking_number: Optional[str] = None,
    organization_id: Optional[int] = None,
    target_user_id: Optional[int] = None,
    db: Optional[Any] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """
    Replay committed domain events after `Last-Event-ID` across FastAPI instances.
    Uses caller's pre-closing session or a short-lived DB session before SSE streaming begins.
    """
    if not last_event_id:
        return {"resync_required": False, "events": []}
    try:
        seq_cursor = int(str(last_event_id).strip())
    except ValueError:
        return {"resync_required": True, "events": []}

    from app.database.session import SessionLocal
    from app.models.reliability import DomainOutboxEvent

    owns_session = db is None
    sess = db if db is not None else SessionLocal()
    try:
        q = sess.query(DomainOutboxEvent)
        if tracking_number:
            q = q.filter(DomainOutboxEvent.tracking_number == tracking_number.strip().upper())
        if organization_id is not None:
            q = q.filter(DomainOutboxEvent.organization_id == organization_id)
        if target_user_id is not None:
            q = q.filter(DomainOutboxEvent.target_user_id == target_user_id)

        earliest = q.order_by(DomainOutboxEvent.id.asc()).first()
        if earliest is not None and earliest.id > seq_cursor + 1:
            return {"resync_required": True, "events": []}

        missed = q.filter(DomainOutboxEvent.id > seq_cursor).order_by(DomainOutboxEvent.id.asc()).limit(limit).all()
        events: List[Dict[str, Any]] = []
        for row in missed:
            try:
                env = json.loads(row.payload_json)
            except Exception:
                env = {"payload": {}}
            if tracking_number:
                events.append(
                    {
                        "event_id": env.get("event_id", row.event_id),
                        "sequence_id": row.id,
                        "type": row.event_type,
                        "event_type": row.event_type,
                        "tracking_number": row.tracking_number,
                        "timestamp": env.get("timestamp"),
                        "payload": env.get("payload", {}),
                    }
                )
            else:
                env["sequence_id"] = row.id
                env["type"] = row.event_type
                events.append(env)
        return {"resync_required": False, "events": events}
    finally:
        if owns_session:
            sess.close()
