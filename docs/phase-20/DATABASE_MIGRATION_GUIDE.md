# LogiFlows Smart Parcel System — Database Migration Guide

**Current Alembic Head:** `8d9e0f1a2b3c`  
**Single-Linear Revision Check:** Verified via `alembic heads` on clean SQLite (`test_phase20_e2e_scenarios` + `1b1960c` fresh migration test).

---

## 1. Linearized Phase 19–20 Migration Chain

During Phase 20 branch integration, parallel sibling migrations (`6f7a8b9c0d1e` BI analytics and `7b8c9d0e1f2a` IELOE orchestration) were reconciled into one single conflict-free linear chain:

| Order | Revision ID | Description |
|---|---|---|
| 1 | `5e6f7a8b9c0d` | Phase 18.2 Virudhunagar composite indexes & hardening |
| 2 | `6a7b8c9d0e1f` | Phase 19 hybrid cloud Firebase/Neon fields |
| 3 | `7b8c9d0e1f2a` | Phase 20 IELOE hub connections, inventory, FFD batches & journeys |
| 4 | `7c8d9e0f1a2b` | Phase 19 BI analytics (`kpi_threshold_configs`, `analytics_export_jobs`) |
| 5 | `8d9e0f1a2b3c` | **HEAD** — Phase 20 complete domain models (18 tables covering Address Book, Warehouse, NDR, Returns, Incidents, Claims, Weight, Support, SLA, Workforce, Fleet, Bulk Booking, Offline Sync) |

---

## 2. Running Migrations Locally

### Using Alembic CLI
```bash
cd backend
alembic current
alembic heads
alembic upgrade head
```

### Using Project Helper Script
```bash
python backend/scripts/migrate.py
```

---

## 3. PostgreSQL / Neon Notes

- `resolve_sqlalchemy_database_url()` in `backend/app/database/session.py` deterministically normalizes `postgres://` and generic `postgresql://` URLs cleanly with `postgresql+psycopg://` when `psycopg` is installed.
- For pooled endpoints vs direct DDL endpoints, configure `DATABASE_URL` (pooled) and `DATABASE_MIGRATION_URL` (direct) separately.
