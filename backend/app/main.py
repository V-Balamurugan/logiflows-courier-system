from contextlib import asynccontextmanager
import asyncio
import sys
from fastapi import FastAPI, Depends, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.config import settings
from app.database.session import engine, Base, SessionLocal, get_db
from app.database.init_db import init_db
from app.middleware.rate_limit import RateLimitMiddleware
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
)


async def _dispatch_worker_loop(stop_event: asyncio.Event):
    from app.models.auto_dispatch import DispatchPolicy
    from app.services.gpfd.worker import DispatchWorker

    poll_s = max(0.5, float(settings.DISPATCH_WORKER_POLL_SECONDS or 1.0))
    while not stop_event.is_set():
        db = SessionLocal()
        try:
            # In manual-first mode, skip background auto-dispatch unless an org opted in
            should_run = (not settings.is_manual_mode) or settings.AUTO_PICKUP_ASSIGNMENT_ENABLED
            if not should_run:
                should_run = (
                    db.query(DispatchPolicy.id)
                    .filter(DispatchPolicy.auto_dispatch_enabled == True)
                    .first()
                    is not None
                )
            if should_run:
                DispatchWorker.run_once(db, max_jobs=20)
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
    env_mode = (settings.ENVIRONMENT or "").strip().lower()
    if settings.DISPATCH_ENABLE_BACKGROUND_WORKER and env_mode != "test" and "pytest" not in sys.modules:
        worker_task = asyncio.create_task(_dispatch_worker_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Enterprise Courier & Logistics Management System API supporting multi-tenant organizations, parcel booking, QR custody, fleet management, and real-time shipment tracking.",
    version="1.0.0",
    lifespan=lifespan,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc"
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


@app.get("/", tags=["Health"])
def root_status():
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "version": "1.0.0",
        "docs_url": "/docs"
    }


@app.get("/health", tags=["Health"])
def health_check(response: Response, db: Session = Depends(get_db)):
    """Active deep health check validating database connectivity."""
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "service": settings.PROJECT_NAME,
        "database": db_status,
        "environment": settings.ENVIRONMENT
    }
