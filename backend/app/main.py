from contextlib import asynccontextmanager
import asyncio
import logging
import sys
import time
from typing import Optional
import uuid
from fastapi import FastAPI, Depends, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.config import Settings, settings
from app.core.exceptions import (
    http_exception_handler,
    unhandled_exception_handler,
    validation_exception_handler,
)
from app.core.logging_config import configure_structured_logging
from app.database.session import engine, Base, SessionLocal, get_db
from app.database.init_db import init_db
from app.middleware.rate_limit import RateLimitMiddleware
from app.services.broadcaster import route_event_broadcaster

configure_structured_logging()
access_logger = logging.getLogger("logiflows.access")
from app.routers import (
    auth,
    organizations,
    branches,
    employees,
    customers,
    parcels,
    assignments,
    vehicles,
    tracking,
    custody,
    analytics,
    linehaul,
    routes,
    webhooks,
    logistics_companies,
    geography,
    locations,
    pickup_dispatch,
    journeys,
    ecosystem,
    centralized,
    dispatch,
    notifications,
    delivery_confirmation,
    lifecycle,
    ml,
    reliability,
    finance,
    regions,
    orchestration,
    agent_operations,
    operations_extended,
    workforce_support,
)


def _run_worker_tick() -> None:
    """Execute one synchronous PlatformWorker tick off the main asyncio event loop."""
    from app.services.platform_worker import PlatformWorker

    db = SessionLocal()
    try:
        PlatformWorker.run_once(db, max_jobs=20)
    except Exception:
        pass
    finally:
        db.close()


async def _dispatch_worker_loop(stop_event: asyncio.Event):
    poll_s = max(0.5, float(settings.DISPATCH_WORKER_POLL_SECONDS or 1.0))
    while not stop_event.is_set():
        await asyncio.to_thread(_run_worker_tick)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_s)
        except asyncio.TimeoutError:
            continue


_SWAGGER_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "font-src 'self' data: https://fonts.gstatic.com; "
    "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net https://validator.swagger.io; "
    "connect-src 'self' https://cdn.jsdelivr.net; "
    "worker-src 'self' blob:"
)
_API_CSP = "default-src 'none'; frame-ancestors 'none'"


class ProbeExemptTrustedHostMiddleware:
    """Enforce ALLOWED_HOSTS on traffic/docs while allowing internal Render health probes."""

    _PROBE_PATHS = {"/live", "/health", "/ready"}

    def __init__(self, app, allowed_hosts: list[str]) -> None:
        self._inner = TrustedHostMiddleware(app, allowed_hosts=allowed_hosts)
        self._passthrough = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") == "http" and scope.get("path") in self._PROBE_PATHS:
            await self._passthrough(scope, receive, send)
            return
        await self._inner(scope, receive, send)


def create_application(runtime_settings: Optional[Settings] = None) -> FastAPI:
    """Create and configure the FastAPI application instance from runtime settings."""
    cfg = runtime_settings or settings
    api_prefix = (cfg.API_V1_STR or "/api/v1").rstrip("/") or "/api/v1"
    docs_enabled = cfg.api_docs_enabled
    docs_paths = {
        "/docs",
        "/docs/",
        "/redoc",
        "/redoc/",
        "/docs/oauth2-redirect",
        f"{api_prefix}/docs",
        f"{api_prefix}/docs/",
    }

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Schema lifecycle is managed via Alembic migrations.
        # Demo seeding is executed via CLI: python -m app.cli seed-demo
        stop_event = asyncio.Event()
        worker_task = None
        redis_listener_task = None
        env_mode = (cfg.ENVIRONMENT or "").strip().lower()
        worker_mode = (cfg.BACKGROUND_WORKER_MODE or "in_process").strip().lower()
        if (
            cfg.DISPATCH_ENABLE_BACKGROUND_WORKER
            and worker_mode == "in_process"
            and env_mode != "test"
            and "pytest" not in sys.modules
        ):
            worker_task = asyncio.create_task(_dispatch_worker_loop(stop_event))
        if cfg.REDIS_URL and env_mode != "test" and "pytest" not in sys.modules:
            redis_listener_task = asyncio.create_task(route_event_broadcaster.start_redis_listener(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            for task in (worker_task, redis_listener_task):
                if task is not None:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass

    application = FastAPI(
        title=cfg.PROJECT_NAME,
        description="Enterprise Courier & Logistics Management System API supporting multi-tenant organizations, parcel booking, QR custody, fleet management, and real-time shipment tracking.",
        version="1.0.0",
        lifespan=lifespan,
        openapi_url="/openapi.json" if docs_enabled else None,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
    )

    @application.middleware("http")
    async def structured_request_logging_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            access_logger.error(
                "Unhandled API error",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": 500,
                    "duration_ms": dur_ms,
                },
            )
            raise
        dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        is_docs_route = docs_enabled and request.url.path in docs_paths
        response.headers["X-Request-Id"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
        response.headers.setdefault(
            "Cross-Origin-Opener-Policy",
            "same-origin-allow-popups" if is_docs_route else "same-origin",
        )
        response.headers.setdefault("Content-Security-Policy", _SWAGGER_CSP if is_docs_route else _API_CSP)
        if request.url.path.startswith(
            (
                f"{api_prefix}/auth",
                f"{api_prefix}/finance",
                f"{api_prefix}/payments",
                f"{api_prefix}/invoices",
                f"{api_prefix}/quotations",
                f"{api_prefix}/refunds",
                f"{api_prefix}/settlements",
            )
        ):
            response.headers.setdefault("Cache-Control", "no-store")
        if cfg.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        access_logger.info(
            "%s %s -> %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            dur_ms,
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": dur_ms,
            },
        )
        return response

    application.add_exception_handler(StarletteHTTPException, http_exception_handler)
    application.add_exception_handler(HTTPException, http_exception_handler)
    application.add_exception_handler(RequestValidationError, validation_exception_handler)
    application.add_exception_handler(Exception, unhandled_exception_handler)

    # Rate Limiting Middleware
    application.add_middleware(
        RateLimitMiddleware,
        max_requests=cfg.RATE_LIMIT_MAX_REQUESTS,
        window_seconds=cfg.RATE_LIMIT_WINDOW_SECONDS,
    )

    # CORS Middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.effective_cors_origins,
        allow_origin_regex=cfg.effective_cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Trusted Host validation (enforces ALLOWED_HOSTS while keeping Render probe paths healthy)
    application.add_middleware(
        ProbeExemptTrustedHostMiddleware,
        allowed_hosts=cfg.allowed_host_list,
    )

    # Include API Routers
    application.include_router(auth.router, prefix=api_prefix)
    application.include_router(organizations.router, prefix=api_prefix)
    application.include_router(branches.router, prefix=api_prefix)
    application.include_router(employees.router, prefix=api_prefix)
    application.include_router(customers.router, prefix=api_prefix)
    application.include_router(parcels.router, prefix=api_prefix)
    application.include_router(assignments.router, prefix=api_prefix)
    application.include_router(vehicles.router, prefix=api_prefix)
    application.include_router(tracking.router, prefix=api_prefix)
    application.include_router(custody.router, prefix=api_prefix)
    application.include_router(analytics.router, prefix=api_prefix)
    application.include_router(linehaul.router, prefix=api_prefix)
    application.include_router(routes.router, prefix=api_prefix)
    application.include_router(webhooks.router, prefix=api_prefix)
    application.include_router(logistics_companies.router, prefix=api_prefix)
    application.include_router(logistics_companies.companies_router, prefix=api_prefix)
    application.include_router(geography.router, prefix=api_prefix)
    application.include_router(locations.router, prefix=api_prefix)
    application.include_router(pickup_dispatch.router, prefix=api_prefix)
    application.include_router(journeys.router, prefix=api_prefix)
    application.include_router(notifications.router, prefix=api_prefix)
    application.include_router(ecosystem.router, prefix=api_prefix)
    application.include_router(centralized.router, prefix=api_prefix)
    application.include_router(dispatch.router, prefix=api_prefix)
    application.include_router(delivery_confirmation.router, prefix=api_prefix)
    application.include_router(lifecycle.router, prefix=api_prefix)
    application.include_router(ml.router, prefix=api_prefix)
    application.include_router(reliability.router, prefix=api_prefix)
    application.include_router(finance.router, prefix=api_prefix)
    application.include_router(regions.router, prefix=api_prefix)
    application.include_router(orchestration.router, prefix=api_prefix)
    application.include_router(agent_operations.router, prefix=api_prefix)
    application.include_router(operations_extended.router, prefix=api_prefix)
    application.include_router(workforce_support.router, prefix=api_prefix)

    if docs_enabled:

        @application.get(f"{api_prefix}/openapi.json", include_in_schema=False)
        def versioned_openapi_schema():
            return JSONResponse(application.openapi())

        @application.get(f"{api_prefix}/docs", include_in_schema=False)
        def versioned_swagger_redirect():
            return RedirectResponse(url="/docs")

    @application.get("/", tags=["Health"])
    def root_status():
        return {
            "status": "online",
            "service": cfg.PROJECT_NAME,
            "version": "1.0.0",
            "docs_url": "/docs" if cfg.api_docs_enabled else None,
            "openapi_url": "/openapi.json" if cfg.api_docs_enabled else None,
        }

    @application.get("/live", tags=["Health"])
    def liveness_check():
        """Lightweight Render liveness probe requiring zero database queries or secret access."""
        return {
            "status": "ok",
            "service": cfg.SERVICE_NAME,
            "environment": cfg.ENVIRONMENT,
        }

    @application.get("/health", tags=["Health"])
    def health_check(response: Response, db: Session = Depends(get_db)):
        """Active health check validating database connectivity without leaking secrets."""
        db_status = "connected"
        try:
            db.execute(text("SELECT 1"))
        except Exception:
            db_status = "unavailable"
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

        from app.integrations.firebase_admin import get_firebase_status

        return {
            "status": "healthy" if db_status == "connected" else "degraded",
            "service": cfg.SERVICE_NAME,
            "database": db_status,
            "environment": cfg.ENVIRONMENT,
            "workflow_mode": "manual" if cfg.is_manual_mode else "auto",
            "background_worker_mode": (cfg.BACKGROUND_WORKER_MODE or "in_process").strip().lower(),
            "db_pool_mode": (cfg.DB_POOL_MODE or "standard").strip().lower(),
            "firebase": get_firebase_status(),
        }

    @application.get("/ready", tags=["Health"])
    def readiness_check(response: Response, db: Session = Depends(get_db)):
        """Readiness probe verifying PostgreSQL/SQLite connectivity, migration revision, and Redis if configured."""
        db_ok = False
        migration_rev = None
        redis_status = "not_configured"
        try:
            db.execute(text("SELECT 1"))
            db_ok = True
            row = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
            migration_rev = row[0] if row else "uninitialized"
        except Exception:
            db_ok = False

        if cfg.REDIS_URL:
            try:
                import redis as sync_redis

                rc = sync_redis.from_url(cfg.REDIS_URL, socket_timeout=1.0)
                redis_status = "connected" if rc.ping() else "unavailable"
            except Exception:
                redis_status = "unavailable"

        from app.integrations.firebase_admin import get_firebase_status

        fb_status = get_firebase_status()
        fb_ok = (not fb_status["firebase_enabled"]) or bool(fb_status["sdk_initialized"])
        ready = db_ok and (redis_status in {"not_configured", "connected"})
        if not ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "ready": ready,
            "database": "connected" if db_ok else "unavailable",
            "alembic_revision": migration_rev,
            "redis": redis_status,
            "firebase_ready": fb_ok,
            "firebase": fb_status,
        }

    return application


app = create_application()
