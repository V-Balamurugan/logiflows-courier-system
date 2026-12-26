"""Controlled Alembic migration utility for Render / Neon PostgreSQL deployments."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.database.session import resolve_sqlalchemy_database_url


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute safe Alembic upgrades & drift checks against Neon/PostgreSQL.")
    parser.add_argument("--check-only", action="store_true", help="Only verify schema revision and check for drift.")
    parser.add_argument("--revision", default="head", help="Target Alembic revision (default: head).")
    args = parser.parse_args()

    raw_url = (settings.DATABASE_MIGRATION_URL or settings.DATABASE_URL or "").strip()
    if not raw_url:
        print("ERROR: Staging/production migrations require PostgreSQL DATABASE_MIGRATION_URL or DATABASE_URL.", file=sys.stderr)
        return 1
    resolved = resolve_sqlalchemy_database_url(raw_url)
    if resolved.startswith("sqlite") and settings.ENVIRONMENT in {"staging", "production"}:
        print("ERROR: Staging/production migrations require PostgreSQL DATABASE_MIGRATION_URL or DATABASE_URL.", file=sys.stderr)
        return 1

    cmds = [
        [sys.executable, "-m", "alembic", "current"],
    ]
    if not args.check_only:
        cmds.append([sys.executable, "-m", "alembic", "upgrade", args.revision])
    cmds.append([sys.executable, "-m", "alembic", "check"])

    for cmd in cmds:
        print(f"[migrate] Running: {' '.join(cmd)}")
        proc = subprocess.run(cmd, cwd=str(BACKEND_ROOT))
        if proc.returncode != 0:
            return proc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
