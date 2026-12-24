# LogiFlows Phase 21 — Local PostgreSQL Database Guide (`logiflows_local`)

## 1. Local Database Policy
- Runtime dependency on Neon or external cloud PostgreSQL is removed for local execution.
- Docker Compose (`docker-compose.virudhunagar.yml`) provisions `logiflows-postgres` (`postgres:16-alpine`) with database `logiflows_local`, persistent named volume `pgdata_virudhunagar`, and healthchecks (`pg_isready`).
- When PostgreSQL 16 is not running locally, SQLite (`backend/logiflows.db`) can be used strictly for single-process rapid native smoke checks, while `logiflows_local` remains the primary local PostgreSQL target for parity, concurrency, and `FOR UPDATE` row locking.

## 2. Database Initialization, Migration & Verification
```powershell
# Start database + Redis containers
.\scripts\local-dev.ps1 db-only

# Apply all Alembic migrations to head
.\scripts\local-dev.ps1 migrate

# Seed Virudhunagar operational prototype dataset
.\scripts\local-dev.ps1 seed

# Verify live PostgreSQL, Alembic head, row counts, Redis, and OSRM health
.\scripts\local-dev.ps1 health
```

Direct verification script:
```bash
cd backend && python scripts/verify_local_postgres.py
```

## 3. SQLAlchemy Connection Routing
- `backend/app/database/session.py` (`resolve_sqlalchemy_database_url`) normalizes `postgres://` and `postgresql://` deterministically to `postgresql+psycopg://`.
- For PostgreSQL 16 local targets (`127.0.0.1:5432` or `postgres-virudhunagar:5432`), use `DB_POOL_MODE=local_default`.
