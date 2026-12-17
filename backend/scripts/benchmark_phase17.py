"""Baseline & post-optimization benchmark script for Phase 17 performance engineering."""
from __future__ import annotations

import asyncio
import ctypes
import json
import logging
import os
import platform
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///./logiflows.db")

from sqlalchemy import text
from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.database.session import SessionLocal
from app.main import app
from app.models.enums import UserRole
from app.models.user import User
from scripts.load_benchmark import run_load_benchmark

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("logiflows.access").setLevel(logging.WARNING)


def _get_ram_gb() -> float | None:
    try:
        if sys.platform == "win32":
            kb = ctypes.c_ulonglong(0)
            if ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kb)):
                return round(kb.value / (1024 * 1024), 2)
        elif Path("/proc/meminfo").exists():
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 * 1024), 2)
    except Exception:
        pass
    return None


def measure_endpoints(iterations: int = 5) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        mgr = db.query(User).filter(User.role == UserRole.BRANCH_MANAGER).first() or admin
        hdr = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role.value)}"} if admin else {}
        mgr_hdr = {"Authorization": f"Bearer {create_access_token(mgr.id, mgr.role.value)}"} if mgr else {}
        is_sqlite = str(db.bind.dialect.name) == "sqlite" if db.bind else True
        plans: Dict[str, Any] = {}
        explain_prefix = "EXPLAIN QUERY PLAN " if is_sqlite else "EXPLAIN ANALYZE "
        sample_queries = {
            "notifications_inbox": "SELECT id, title, is_read FROM notifications WHERE target_user_id = 1 AND is_read = 0 ORDER BY created_at DESC LIMIT 50",
            "parcels_org_status": "SELECT id, tracking_number, delivery_status FROM parcels WHERE booking_organization_id = 1 ORDER BY created_at DESC LIMIT 50",
            "logistics_companies_district": "SELECT id, company_name, district FROM logistics_companies ORDER BY id LIMIT 50",
            "branches_org": "SELECT id, branch_name, city FROM branches WHERE organization_id = 1 ORDER BY id LIMIT 50",
        }
        for name, sql in sample_queries.items():
            try:
                rows = db.execute(text(f"{explain_prefix}{sql}")).fetchall()
                plans[name] = [list(r) for r in rows]
            except Exception as e:
                plans[name] = [str(e)]
    finally:
        db.close()

    client = TestClient(app)
    targets = [
        ("dashboard_analytics", "/api/v1/analytics/dashboard", hdr),
        ("centralized_companies", "/api/v1/centralized/companies?page=1&page_size=20", hdr),
        ("tn_companies_dir", "/api/v1/companies?page=1&page_size=50", hdr),
        ("notifications_list", "/api/v1/notifications?limit=50", hdr),
        ("ml_delay_risks", "/api/v1/ml/delay-risks?page=1&page_size=20", hdr),
        ("operations_center", "/api/v1/lifecycle/operations-center", mgr_hdr),
        ("branches_list", "/api/v1/branches/?limit=50", hdr),
    ]
    endpoints: Dict[str, Any] = {}
    for label, path, headers in targets:
        timings: List[float] = []
        statuses: List[int] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            r = client.get(path, headers=headers)
            timings.append(round((time.perf_counter() - t0) * 1000.0, 2))
            statuses.append(r.status_code)
        s = sorted(timings)
        endpoints[label] = {
            "path": path,
            "statuses": statuses,
            "min_ms": s[0],
            "median_ms": round(statistics.median(s), 2),
            "p95_ms": s[min(len(s) - 1, int(0.95 * (len(s) - 1)))],
            "max_ms": s[-1],
        }

    load_40 = asyncio.run(run_load_benchmark(concurrency=40, requests_per_worker=3))
    return {
        "hardware": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
            "ram_gb": _get_ram_gb(),
        },
        "endpoints": endpoints,
        "load_40_workers_120_reqs": load_40,
        "query_plans": plans,
    }


if __name__ == "__main__":
    out = measure_endpoints()
    print(json.dumps(out, indent=2))
