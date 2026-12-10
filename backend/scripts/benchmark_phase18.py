"""Phase 18 financial API latency, cache speedup & SQL query plan benchmark."""
from __future__ import annotations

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

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("logiflows.access").setLevel(logging.WARNING)


def measure_phase18(iterations: int = 10) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first()
        hdr = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role.value)}"} if admin else {}
        is_sqlite = str(db.bind.dialect.name) == "sqlite" if db.bind else True
        explain_prefix = "EXPLAIN QUERY PLAN " if is_sqlite else "EXPLAIN ANALYZE "
        sample_queries = {
            "payments_org_status": "SELECT id, payment_ref, status FROM payments WHERE organization_id = 1 AND status = 'CAPTURED' ORDER BY created_at DESC LIMIT 50",
            "quotations_org_exp": "SELECT id, quotation_number, status FROM quotations WHERE organization_id = 1 AND status = 'ACTIVE' ORDER BY expires_at DESC LIMIT 50",
            "invoices_period": "SELECT id, invoice_number, total_inr FROM invoices WHERE accounting_period = '2026-27' LIMIT 50",
        }
        plans: Dict[str, Any] = {}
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
        ("finance_overview_uncached", "/api/v1/finance/overview?bypass_cache=true", hdr),
        ("finance_overview_cached", "/api/v1/finance/overview", hdr),
        ("payments_list", "/api/v1/payments?limit=50", hdr),
        ("invoices_list", "/api/v1/invoices?limit=50", hdr),
        ("cod_summary", "/api/v1/cod/summary", hdr),
        ("ledger_accounts", "/api/v1/finance/ledger/accounts", hdr),
    ]
    endpoints: Dict[str, Any] = {}
    for label, path, headers in targets:
        timings: List[float] = []
        statuses: List[int] = []
        # warmup 1st request for cached route
        if label == "finance_overview_cached":
            client.get(path, headers=headers)
        for _ in range(iterations):
            t0 = time.perf_counter()
            r = client.get(path, headers=headers)
            timings.append(round((time.perf_counter() - t0) * 1000.0, 2))
            statuses.append(r.status_code)
        s = sorted(timings)
        endpoints[label] = {
            "path": path,
            "statuses": sorted(set(statuses)),
            "min_ms": s[0],
            "median_ms": round(statistics.median(s), 2),
            "p95_ms": s[min(len(s) - 1, int(0.95 * (len(s) - 1)))],
            "max_ms": s[-1],
        }

    return {
        "hardware": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "endpoints": endpoints,
        "query_plans": plans,
    }


if __name__ == "__main__":
    print(json.dumps(measure_phase18(), indent=2))
