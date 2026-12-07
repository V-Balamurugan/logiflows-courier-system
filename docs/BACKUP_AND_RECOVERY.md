# LogiFlows Global Limited — Backup & Disaster Recovery Specification

## 1. Recovery Objectives (Initial Proposed Targets)

- **Recovery Point Objective (RPO):** `<= 24 hours` (daily automated `pg_dump` schedule in `docker-compose.prod.yml`).
- **Recovery Time Objective (RTO):** `<= 4 hours` (automated `restore_postgres.sh` + immutable image re-provisioning).

---

## 2. Backup Scope & Scripts

- **PostgreSQL Custom Dump & Checksum (`deploy/scripts/backup_postgres.sh`):**
  - Runs `pg_dump -Fc --no-owner --no-acl` against PostgreSQL 16.
  - Computes `sha256sum` integrity digest and runs `pg_restore -l` header verification immediately after every backup.
  - Supports optional AES-256 symmetric GPG encryption via `BACKUP_ENCRYPTION_PASSPHRASE` (`gpg -c`).
  - Prunes local backup files older than `BACKUP_RETENTION_DAYS` (default `30`).
- **Off-Server Replication:** Configure cron / object-storage sync (e.g., `rclone sync /var/lib/docker/volumes/pgbackups_prod` to encrypted off-site storage) after each nightly backup.
- **Persistent Proof-of-Delivery & Env Artifacts:** Include `.env.production` (encrypted vault backup), TLS certs or renewal config, and `Signature` evidence records (stored directly in `proof_of_deliveries` / object storage if externalized).

---

## 3. Isolated Restoration Verification Procedure (`deploy/scripts/restore_postgres.sh`)

Never declare disaster recovery complete without periodically testing restoration into an isolated database:
```bash
docker compose -f docker-compose.prod.yml exec backup \
  /bin/sh /usr/local/bin/restore_postgres.sh /backups/logiflows_<YYYYMMDDTHHMMSSZ>.dump logiflows_restore_verify
```
Check checksum verification output, zero transaction errors, and restored table count before promoting or swapping databases.
