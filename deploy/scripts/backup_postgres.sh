#!/usr/bin/env sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/logiflows_${POSTGRES_DB}_${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"
export PGPASSWORD="${POSTGRES_PASSWORD}"

pg_dump \
  -h "${PGHOST:-postgres}" \
  -U "${POSTGRES_USER}" \
  -d "${POSTGRES_DB}" \
  -Fc \
  --no-owner \
  --no-acl \
  -f "${OUT_FILE}"

sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"

# Verify archive readability
pg_restore -l "${OUT_FILE}" >/dev/null

# Optional GPG encryption if passphrase supplied
if [ -n "${BACKUP_ENCRYPTION_PASSPHRASE:-}" ] && command -v gpg >/dev/null 2>&1; then
  gpg --batch --yes --passphrase "${BACKUP_ENCRYPTION_PASSPHRASE}" -c "${OUT_FILE}"
  sha256sum "${OUT_FILE}.gpg" > "${OUT_FILE}.gpg.sha256"
  rm -f "${OUT_FILE}" "${OUT_FILE}.sha256"
fi

# Prune backups older than retention window
find "${BACKUP_DIR}" -type f -name "logiflows_*.dump*" -mtime +"${RETENTION_DAYS}" -delete
echo "Backup verified and stored at ${OUT_FILE}"
