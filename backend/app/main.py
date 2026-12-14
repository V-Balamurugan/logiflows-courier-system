from contextlib import asynccontextmanager
import asyncio
import logging
import sys
import time
import uuid
from fastapi import FastAPI, Depends, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.config import settings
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
)


async def _dispatch_worker_loop(stop_event: asyncio.Event):
    from app.services.platform_worker import PlatformWorker

    poll_s = max(0.5, float(settings.DISPATCH_WORKER_POLL_SECONDS or 1.0))
    while not stop_event.is_set():
        db = SessionLocal()
        try:
            PlatformWorker.run_once(db, max_jobs=20)
        except Exception:
            pass
        finally:
            db.close()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_s)
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema lifecycle is managed via Alembic migrations.
    # Demo seeding is executed via CLI: python -m app.cli seed-demo
    stop_event = asyncio.Event()
    worker_task = None
    redis_listener_task = None
    env_mode = (settings.ENVIRONMENT or "").strip().lower()
    worker_mode = (settings.BACKGROUND_WORKER_MODE or "in_process").strip().lower()
    if (
        settings.DISPATCH_ENABLE_BACKGROUND_WORKER
        and worker_mode == "in_process"
        and env_mode != "test"
        and "pytest" not in sys.modules
    ):
        worker_task = asyncio.create_task(_dispatch_worker_loop(stop_event))
    if settings.REDIS_URL and env_mode != "test" and "pytest" not in sys.modules:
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


docs_enabled = settings.api_docs_enabled
app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Enterprise Courier & Logistics Management System API supporting multi-tenant organizations, parcel booking, QR custody, fleet management, and real-time shipment tracking.",
    version="1.0.0",
    lifespan=lifespan,
    openapi_url=f"{settings.API_V1_STR}/openapi.json" if docs_enabled else None,
    docs_url="/docs" if docs_enabled else None,
    redoc_url="/redoc" if docs_enabled else None,
)


@app.middleware("http")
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
    response.headers["X-Request-Id"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if request.url.path.startswith(
        (
            f"{settings.API_V1_STR}/auth",
            f"{settings.API_V1_STR}/finance",
            f"{settings.API_V1_STR}/payments",
            f"{settings.API_V1_STR}/invoices",
            f"{settings.API_V1_STR}/quotations",
            f"{settings.API_V1_STR}/refunds",
            f"{settings.API_V1_STR}/settlements",
        )
    ):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.is_production:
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


@app.exception_handler(Exception)
async def sanitized_unhandled_exception_handler(request: Request, exc: Exception):
    """Fail safely without exposing raw tracebacks, SQL errors, or secrets to clients."""
    request_id = getattr(request.state, "request_id", None) or uuid.uuid4().hex[:16]
    access_logger.exception(
        "Unhandled application exception [%s]: %s",
        request_id,
        type(exc).__name__,
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "An internal server error occurred. Please retry or contact support.",
            "request_id": request_id,
        },
        headers={
            "X-Request-Id": request_id,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )

# Rate Limiting Middleware
app.add_middleware(
    RateLimitMiddleware,
    max_requests=settings.RATE_LIMIT_MAX_REQUESTS,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API Routers
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(organizations.router, prefix=settings.API_V1_STR)
app.include_router(branches.router, prefix=settings.API_V1_STR)
app.include_router(employees.router, prefix=settings.API_V1_STR)
app.include_router(customers.router, prefix=settings.API_V1_STR)
app.include_router(parcels.router, prefix=settings.API_V1_STR)
app.include_router(assignments.router, prefix=settings.API_V1_STR)
app.include_router(vehicles.router, prefix=settings.API_V1_STR)
app.include_router(tracking.router, prefix=settings.API_V1_STR)
app.include_router(custody.router, prefix=settings.API_V1_STR)
app.include_router(analytics.router, prefix=settings.API_V1_STR)
app.include_router(linehaul.router, prefix=settings.API_V1_STR)
app.include_router(routes.router, prefix=settings.API_V1_STR)
app.include_router(webhooks.router, prefix=settings.API_V1_STR)
app.include_router(logistics_companies.router, prefix=settings.API_V1_STR)
app.include_router(logistics_companies.companies_router, prefix=settings.API_V1_STR)
app.include_router(geography.router, prefix=settings.API_V1_STR)
app.include_router(locations.router, prefix=settings.API_V1_STR)
app.include_router(pickup_dispatch.router, prefix=settings.API_V1_STR)
app.include_router(journeys.router, prefix=settings.API_V1_STR)
app.include_router(notifications.router, prefix=settings.API_V1_STR)
app.include_router(ecosystem.router, prefix=settings.API_V1_STR)
app.include_router(centralized.router, prefix=settings.API_V1_STR)
app.include_router(dispatch.router, prefix=settings.API_V1_STR)
app.include_router(delivery_confirmation.router, prefix=settings.API_V1_STR)
app.include_router(lifecycle.router, prefix=settings.API_V1_STR)
app.include_router(ml.router, prefix=settings.API_V1_STR)
app.include_router(reliability.router, prefix=settings.API_V1_STR)
app.include_router(finance.router, prefix=settings.API_V1_STR)
app.include_router(regions.router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Health"])
def root_status():
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "version": "1.0.0",
        "docs_url": "/docs" if settings.api_docs_enabled else None,
    }


@app.get("/live", tags=["Health"])
def liveness_check():
    """Lightweight Render liveness probe requiring zero database queries or secret access."""
    return {
        "status": "ok",
        "service": settings.SERVICE_NAME,
        "environment": settings.ENVIRONMENT,
    }


@app.get("/health", tags=["Health"])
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
        "service": settings.SERVICE_NAME,
        "database": db_status,
        "environment": settings.ENVIRONMENT,
        "workflow_mode": "manual" if settings.is_manual_mode else "auto",
        "background_worker_mode": (settings.BACKGROUND_WORKER_MODE or "in_process").strip().lower(),
        "db_pool_mode": (settings.DB_POOL_MODE or "standard").strip().lower(),
        "firebase": get_firebase_status(),
    }


@app.get("/ready", tags=["Health"])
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

    if settings.REDIS_URL:
        try:
            import redis as sync_redis

            rc = sync_redis.from_url(settings.REDIS_URL, socket_timeout=1.0)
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
