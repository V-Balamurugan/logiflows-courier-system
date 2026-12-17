"""Tenant-scoped read cache (Redis-backed with bounded in-process TTL fallback and single-flight stampede protection)."""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from app.core.config import settings

logger = logging.getLogger(__name__)

try:
    import redis as sync_redis
except ImportError:  # pragma: no cover
    sync_redis = None  # type: ignore


class CacheService:
    """
    Bounded TTL cache strictly for read-heavy summaries, geo metadata, route matrices & analytics.
    NEVER used as authority for parcel custody, assignment locks, vehicle availability, OTP, or auth.
    """

    def __init__(self, max_local_entries: int = 512):
        self._local: Dict[str, Tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._inflight: Dict[str, threading.Lock] = {}
        self._max_local = max_local_entries
        self._redis_client: Optional[Any] = None

    def _get_redis(self):
        if settings.ENVIRONMENT == "test":
            return None
        if self._redis_client is None and settings.REDIS_URL and sync_redis is not None:
            try:
                self._redis_client = sync_redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.0)
            except Exception:
                self._redis_client = None
        return self._redis_client

    def get(self, key: str) -> Optional[Any]:
        rc = self._get_redis()
        if rc is not None:
            try:
                raw = rc.get(f"logiflows:cache:{key}")
                if raw is not None:
                    return json.loads(raw)
            except Exception as e:
                logger.debug("Redis cache get degraded cleanly: %s", e)

        now = time.monotonic()
        with self._lock:
            entry = self._local.get(key)
            if not entry:
                return None
            exp, val = entry
            if exp < now:
                self._local.pop(key, None)
                return None
            return val

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = max(1, int(ttl_seconds or settings.CACHE_DEFAULT_TTL_SECONDS or 60))
        rc = self._get_redis()
        if rc is not None:
            try:
                rc.set(f"logiflows:cache:{key}", json.dumps(value, default=str), ex=ttl)
            except Exception as e:
                logger.debug("Redis cache set degraded cleanly: %s", e)

        with self._lock:
            if len(self._local) >= self._max_local:
                # Evict oldest 10%
                drop_keys = list(self._local.keys())[: max(1, self._max_local // 10)]
                for dk in drop_keys:
                    self._local.pop(dk, None)
            self._local[key] = (time.monotonic() + ttl, value)

    def get_or_load(self, key: str, loader: Callable[[], Any], ttl_seconds: Optional[int] = None) -> Any:
        cached = self.get(key)
        if cached is not None:
            return cached

        with self._lock:
            if key not in self._inflight:
                self._inflight[key] = threading.Lock()
            sf_lock = self._inflight[key]

        with sf_lock:
            cached2 = self.get(key)
            if cached2 is not None:
                return cached2
            val = loader()
            if val is not None:
                self.set(key, val, ttl_seconds=ttl_seconds)
            return val

    def invalidate_prefix(self, prefix: str) -> None:
        with self._lock:
            for k in [k for k in self._local.keys() if k.startswith(prefix)]:
                self._local.pop(k, None)
        rc = self._get_redis()
        if rc is not None:
            try:
                cursor = 0
                pattern = f"logiflows:cache:{prefix}*"
                while True:
                    cursor, keys = rc.scan(cursor=cursor, match=pattern, count=100)
                    if keys:
                        rc.delete(*keys)
                    if cursor == 0:
                        break
            except Exception as e:
                logger.debug("Redis cache invalidation degraded cleanly: %s", e)

    def clear_all(self) -> None:
        with self._lock:
            self._local.clear()


cache_service = CacheService()
