# LogiFlows Phase 21 — Local Backup & Restore Procedures

## 1. Docker PostgreSQL Backup & Restore (`logiflows_local`)
Create a logical SQL dump from `logiflows-postgres`:
```powershell
.\scripts\local-dev.ps1 backup
# Default output: backend/artifacts/logiflows_local_backup.sql
```
Restore into `logiflows_local`:
```powershell
.\scripts\local-dev.ps1 restore
```
Linux/macOS equivalents:
```bash
./scripts/local-dev.sh backup
./scripts/local-dev.sh restore
```

## 2. Automated Verification Scripts
- **SQLite Snapshot & Integrity Verification**:
  ```powershell
  .\scripts\local-dev.ps1 backup-verify
  # Runs: python backend/scripts/verify_backup_restore.py
  ```
- **PostgreSQL 16 Full `pg_dump` / `pg_restore` DR Verification**:
  ```bash
  cd backend && python scripts/verify_postgres_dr.py
  ```
  Requires live PostgreSQL 16 (`logiflows-postgres`) and verifies table row counts, double-entry ledger balance, custody timeline integrity, and `alembic_version` parity.
