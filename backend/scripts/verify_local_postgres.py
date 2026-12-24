"""Verify local PostgreSQL (`logiflows_local`), Redis, and OSRM runtime readiness."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import httpx
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.database.session import resolve_sqlalchemy_database_url


def verify_local_infrastructure() -> dict:
    db_url = resolve_sqlalchemy_database_url(os.getenv("DATABASE_URL") or settings.DATABASE_URL)
    report: dict = {
        "environment": settings.ENVIRONMENT,
        "database_scheme": db_url.split("://", 1)[0],
        "postgres_connected": False,
        "alembic_version": None,
        "table_counts": {},
        "redis_connected": False,
        "osrm_reachable": False,
        "osrm_base_url": settings.OSRM_BASE_URL,
    }

    if db_url.startswith("postgresql"):
        engine = create_engine(db_url, pool_pre_ping=True)
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                report["postgres_connected"] = True
                try:
                    report["alembic_version"] = str(
                        conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar() or ""
                    )
                except Exception as exc:
                    report["alembic_error"] = str(exc)
                for tbl in ("organizations", "branches", "users", "vehicles", "parcels", "payments"):
                    try:
                        report["table_counts"][tbl] = int(
                            conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0
                        )
                    except Exception:
                        report["table_counts"][tbl] = None
        finally:
            engine.dispose()

    redis_url = (getattr(settings, "REDIS_URL", "") or os.getenv("REDIS_URL") or "").strip()
    if redis_url:
        try:
            import redis

            client = redis.from_url(redis_url, socket_connect_timeout=2.0, socket_timeout=2.0)
            report["redis_connected"] = bool(client.ping())
        except Exception as exc:
            report["redis_error"] = str(exc)

    osrm_url = (settings.OSRM_BASE_URL or "").rstrip("/")
    if osrm_url:
        try:
            resp = httpx.get(f"{osrm_url}/health", timeout=2.0)
            report["osrm_reachable"] = resp.status_code == 200
        except Exception as exc:
            report["osrm_error"] = str(exc)

    return report


if __name__ == "__main__":
    data = verify_local_infrastructure()
    print(json.dumps(data, indent=2))
    if not data["postgres_connected"]:
        sys.exit(1)
