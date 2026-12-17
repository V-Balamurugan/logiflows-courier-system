"""Cross-platform external PlatformWorker launcher (Windows / Ubuntu) targeting Neon PostgreSQL."""
from __future__ import annotations

import argparse
from pathlib import Path
import signal
import sys
import time

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.database.session import SessionLocal
from app.services.platform_worker import PlatformWorker

_RUNNING = True


def _handle_stop(signum, _frame):
    global _RUNNING
    print(f"[worker] Received signal {signum}; shutting down after current sweep...")
    _RUNNING = False


def main() -> int:
    parser = argparse.ArgumentParser(description="Run LogiFlows external background worker cleanly.")
    parser.add_argument("--once", action="store_true", help="Execute a single worker sweep and exit.")
    parser.add_argument("--interval", type=float, default=2.0, help="Seconds between worker sweeps.")
    parser.add_argument("--max-jobs", type=int, default=25, help="Max background jobs per sweep.")
    args = parser.parse_args()

    signal.signal(signal.SIGINT, _handle_stop)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_stop)

    mode = (settings.BACKGROUND_WORKER_MODE or "external").strip().lower()
    print(
        f"[worker] Starting LogiFlows external PlatformWorker (mode={mode}, "
        f"workflow={'manual' if settings.is_manual_mode else 'auto'}, interval={args.interval}s)"
    )

    while _RUNNING:
        db = SessionLocal()
        try:
            res = PlatformWorker.run_once(db, max_jobs=args.max_jobs)
            if res.get("jobs_processed") or res.get("jobs_failed"):
                print(f"[worker] Sweep complete: {res}")
        except Exception as exc:
            print(f"[worker] Sweep error: {type(exc).__name__}: {exc}", file=sys.stderr)
        finally:
            db.close()

        if args.once:
            break
        time.sleep(max(0.5, float(args.interval)))

    print("[worker] Clean exit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
