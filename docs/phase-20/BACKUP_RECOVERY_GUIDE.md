# LogiFlows Smart Parcel System — Backup & Disaster Recovery Guide

**Verification Script:** `backend/scripts/verify_backup_restore.py`  
**Observed Verification Run:** `2026-12-20` (`ENVIRONMENT=test python backend/scripts/verify_backup_restore.py`)

---

## 1. Directly Observed Backup & Restore Round-Trip Result

| Check Item | Observed Output |
|---|---|
| Status | **PASSED** |
| Online SQLite Snapshot Backup & Clean Restore | **verified** (`PRAGMA integrity_check = ok`) |
| `pg_dump` / `pg_restore` host binaries | `pg_dump_available: false`, `pg_restore_available: false` *(Docker Desktop paused on host)* |
| Row Count Parity (`before == after`) | `organizations: 3`, `branches: 12`, `users: 76`, `vehicles: 36`, `parcels: 30`, `geo_districts: 38` |

---

## 2. Standard PostgreSQL Disaster Recovery Commands (When Docker / `pg_dump` Active)

```bash
# Backup logical dump from Virudhunagar compose PostgreSQL
docker compose -f docker-compose.virudhunagar.yml exec -T postgres pg_dump -U postgres -Fc logiflows_virudhunagar > backup.dump

# Restore to clean database and verify Alembic head
docker compose -f docker-compose.virudhunagar.yml exec -T postgres pg_restore -U postgres -d logiflows_virudhunagar --clean --if-exists < backup.dump
python backend/scripts/verify_postgres_dr.py
```

Also see root scripts `verify_backup_restore.py` and `verify_postgres_dr.py` for automated table parity assertions.
