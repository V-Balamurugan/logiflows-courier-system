#!/usr/bin/env bash
# LogiFlows Global Limited — External Ubuntu Worker Runner (Phase 19 Zero-Cost Architecture)
# Runs PlatformWorker cleanly against Neon PostgreSQL outside Render Free's sleeping web dyno.
# Usage:
#   chmod +x deploy/ubuntu/run_worker.sh
#   LOGIFLOWS_ENV_FILE=./backend/.env ./deploy/ubuntu/run_worker.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
ENV_FILE="${LOGIFLOWS_ENV_FILE:-${BACKEND_DIR}/.env}"
POLL_INTERVAL="${WORKER_POLL_INTERVAL_SECONDS:-2.0}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "ERROR: Environment file not found at ${ENV_FILE}. Set LOGIFLOWS_ENV_FILE cleanly." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "${ENV_FILE}"
set +a

export BACKGROUND_WORKER_MODE="${BACKGROUND_WORKER_MODE:-external_ubuntu}"
export DB_POOL_MODE="${DB_POOL_MODE:-serverless_nullpool}"

cd "${BACKEND_DIR}"

echo "[logiflows-worker] Verifying Neon PostgreSQL connectivity..."
"${PYTHON_BIN}" -m app.cli check-db

echo "[logiflows-worker] Starting PlatformWorker loop (mode=${BACKGROUND_WORKER_MODE}, interval=${POLL_INTERVAL}s)..."
exec "${PYTHON_BIN}" -m app.cli run-platform-worker --interval "${POLL_INTERVAL}"
