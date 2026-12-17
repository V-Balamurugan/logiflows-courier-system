# Phase 19-R — Neon PostgreSQL Migration Strategy

**Current Verified Schema Head:** `6a7b8c9d0e1f`  
**Verified Drift State:** `No new upgrade operations detected.` (`alembic check` on Neon `neondb` PostgreSQL 18.7)

---

## 1. Controlled Migration Procedure (`backend/scripts/migrate.py`)

Because Render Free does not include paid pre-deploy hooks and running `alembic upgrade` inside `startCommand` risks concurrent schema lock races during restarts, execute migrations manually or from CI **before** deploying incompatible backend releases:

### Windows PowerShell
```powershell
cd backend
$env:DATABASE_MIGRATION_URL="postgresql+psycopg://<USER>:<PASSWORD>@<DIRECT_NEON_HOST>/neondb?sslmode=require"
python scripts/migrate.py
```

### Ubuntu / Linux
```bash
cd backend
export DATABASE_MIGRATION_URL="postgresql+psycopg://<USER>:<PASSWORD>@<DIRECT_NEON_HOST>/neondb?sslmode=require"
python3 scripts/migrate.py
```

- [`backend/alembic/env.py`](../backend/alembic/env.py) automatically uses `DATABASE_MIGRATION_URL` (direct non-pooler Neon endpoint for fast transactional DDL locks) and falls back to `DATABASE_URL` when unset, normalizing bare `postgres://` or `postgresql://` URLs via `resolve_sqlalchemy_database_url(...)`.
- Add `--check-only` to verify `alembic current` + `alembic check` without mutating schema.

---

## 2. Backup & Rollback Procedure

1. **Before Risky Schema Changes:** Capture a custom-format backup from an authorized terminal:
   ```bash
   pg_dump --format=custom --no-owner --file=pre_deploy_neon_$(date +%Y%m%d_%H%M%S).dump "$DATABASE_MIGRATION_URL"
   ```
   *(On Windows PowerShell use `(Get-Date -Format 'yyyyMMdd_HHmmss')` for filename timestamp.)*
2. **Revision Downgrade (Only When Safe & Reviewed):**
   ```bash
   python -m alembic downgrade -1
   ```
3. **Never Run Destructive Startup Resets:** Application startup in `backend/app/main.py` never drops tables, never calls `Base.metadata.create_all()` blindly over production schemas, and never auto-seeds demo rows (`DEMO_DATA_ENABLED=false`).
