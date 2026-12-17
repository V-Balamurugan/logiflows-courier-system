"""Sliding-window IP rate limiter with optional Redis cluster backend and in-memory fallback."""
from collections import defaultdict
import time
from typing import Dict, List, Optional, Tuple

from fastapi import Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings

try:
    import redis
except ImportError:  # pragma: no cover
    redis = None  # type: ignore


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window IP rate limiter for authentication, OTP verification, and public tracking endpoints."""

    def __init__(self, app, max_requests: int = 20, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, List[float]] = defaultdict(list)
        self._redis_client: Optional[object] = None
        self.rate_limited_exact: set[Tuple[str, str]] = {
            ("POST", f"{settings.API_V1_STR}/auth/login"),
            ("POST", f"{settings.API_V1_STR}/auth/register"),
            ("POST", f"{settings.API_V1_STR}/auth/refresh"),
            ("POST", f"{settings.API_V1_STR}/employees/accept-invite"),
        }
        self.rate_limited_prefixes: List[Tuple[str, str]] = [
            ("GET", f"{settings.API_V1_STR}/tracking/public"),
            ("POST", f"{settings.API_V1_STR}/confirm-delivery"),
        ]

    def _get_sync_redis(self):
        if (
            self._redis_client is None
            and settings.REDIS_URL
            and settings.RATE_LIMIT_REDIS_ENABLED
            and redis is not None
        ):
            try:
                self._redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=1.5)
            except Exception:
                self._redis_client = None
        return self._redis_client

    def _is_limited_redis(self, client_ip: str, path_key: str) -> Optional[int]:
        client = self._get_sync_redis()
        if not client:
            return None
        try:
            bucket = int(time.time() // self.window_seconds)
            key = f"logiflows:rl:{path_key}:{client_ip}:{bucket}"
            count = client.incr(key)
            if count == 1:
                client.expire(key, self.window_seconds + 5)
            if count > self.max_requests:
                return max(1, self.window_seconds - int(time.time() % self.window_seconds))
            return 0
        except Exception:
            return None

    async def dispatch(self, request: Request, call_next) -> Response:
        if settings.ENVIRONMENT == "test":
            return await call_next(request)

        is_rate_limited = (
            (request.method, request.url.path) in self.rate_limited_exact
            or any(
                request.method == method and request.url.path.startswith(prefix)
                for method, prefix in self.rate_limited_prefixes
            )
        )

        if is_rate_limited:
            client_ip = request.client.host if request.client else "127.0.0.1"
            forwarded_for = request.headers.get("X-Forwarded-For")
            if forwarded_for:
                client_ip = forwarded_for.split(",")[0].strip()

            redis_retry = self._is_limited_redis(client_ip, request.url.path)
            if redis_retry is not None:
                if redis_retry > 0:
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": "Too many requests. Please try again after cooldown."},
                        headers={"Retry-After": str(redis_retry)},
                    )
                return await call_next(request)

            now = time.time()
            timestamps = self._requests[client_ip]
            cutoff = now - self.window_seconds
            self._requests[client_ip] = [ts for ts in timestamps if ts > cutoff]

            if len(self._requests[client_ip]) >= self.max_requests:
                retry_after = int(self.window_seconds - (now - self._requests[client_ip][0]))
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Too many requests. Please try again after cooldown."},
                    headers={"Retry-After": str(max(1, retry_after))},
                )

            self._requests[client_ip].append(now)

        return await call_next(request)
