"""Concurrent workload benchmark measuring median, P95, P99 latency and error rate."""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DATABASE_URL", "sqlite:///./logiflows.db")

import httpx

from app.core.security import create_access_token
from app.database.session import SessionLocal
from app.models.enums import UserRole
from app.models.user import User
from app.main import app


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


async def run_load_benchmark(concurrency: int = 40, requests_per_worker: int = 3) -> dict:
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        mgr = db.query(User).filter(User.role == UserRole.BRANCH_MANAGER).first() or admin
        admin_hdr = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role.value)}"} if admin else {}
        mgr_hdr = {"Authorization": f"Bearer {create_access_token(mgr.id, mgr.role.value)}"} if mgr else {}
    finally:
        db.close()

    transport = httpx.ASGITransport(app=app)
    latencies: list[float] = []
    errors = 0

    endpoints = [
        ("GET", "/health", {}),
        ("GET", "/ready", {}),
        ("GET", "/api/v1/lifecycle/workflow-mode", {}),
        ("GET", "/api/v1/centralized/companies?page=1&page_size=20", admin_hdr),
        ("GET", "/api/v1/analytics/dashboard", admin_hdr),
        ("GET", "/api/v1/lifecycle/operations-center", mgr_hdr),
    ]

    async with httpx.AsyncClient(transport=transport, base_url="http://benchmark.local") as client:
        async def _worker(wid: int):
            nonlocal errors
            for step in range(requests_per_worker):
                method, url, hdrs = endpoints[(wid + step) % len(endpoints)]
                t0 = time.perf_counter()
                try:
                    resp = await client.request(method, url, headers=hdrs)
                    if resp.status_code >= 500:
                        errors += 1
                except Exception:
                    errors += 1
                latencies.append((time.perf_counter() - t0) * 1000.0)

        t_start = time.perf_counter()
        await asyncio.gather(*(_worker(i) for i in range(concurrency)))
        total_s = max(0.001, time.perf_counter() - t_start)

    sorted_l = sorted(latencies)
    return {
        "total_requests": len(latencies),
        "concurrency": concurrency,
        "duration_seconds": round(total_s, 3),
        "throughput_rps": round(len(latencies) / total_s, 2),
        "error_count": errors,
        "error_rate_pct": round((errors / max(1, len(latencies))) * 100.0, 2),
        "median_ms": round(statistics.median(sorted_l), 2) if sorted_l else 0.0,
        "p95_ms": _percentile(sorted_l, 95),
        "p99_ms": _percentile(sorted_l, 99),
        "max_ms": round(max(sorted_l), 2) if sorted_l else 0.0,
    }


if __name__ == "__main__":
    result = asyncio.run(run_load_benchmark())
    print(json.dumps(result, indent=2))
