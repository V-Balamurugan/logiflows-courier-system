#!/usr/bin/env sh
set -eu

if [ "$#" -lt 2 ]; then
  echo "Usage: $0 <backup_file.dump> <target_database_name>" >&2
  exit 1
fi

BACKUP_FILE="$1"
TARGET_DB="$2"
PGHOST="${PGHOST:-postgres}"
PGUSER="${POSTGRES_USER:-postgres}"

if [ ! -f "${BACKUP_FILE}" ]; then
  echo "Backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

if [ -f "${BACKUP_FILE}.sha256" ]; then
  sha256sum -c "${BACKUP_FILE}.sha256"
fi

export PGPASSWORD="${POSTGRES_PASSWORD}"

psql -h "${PGHOST}" -U "${PGUSER}" -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"${TARGET_DB}\";"
psql -h "${PGHOST}" -U "${PGUSER}" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"${TARGET_DB}\";"
pg_restore -h "${PGHOST}" -U "${PGUSER}" -d "${TARGET_DB}" --no-owner --no-acl --single-transaction "${BACKUP_FILE}"

# Verify restored table count
TABLE_COUNT="$(psql -h "${PGHOST}" -U "${PGUSER}" -d "${TARGET_DB}" -At -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public';")"
echo "Isolated restore succeeded into '${TARGET_DB}' (${TABLE_COUNT} tables)."
