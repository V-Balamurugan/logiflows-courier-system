#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/docker-compose.virudhunagar.yml"
ACTION="${1:-status}"

case "$ACTION" in
  up)
    docker compose -f "$COMPOSE_FILE" up -d --build
    ;;
  up-firebase)
    docker compose -f "$COMPOSE_FILE" --profile firebase up -d --build
    ;;
  down)
    docker compose -f "$COMPOSE_FILE" --profile firebase down
    ;;
  restart)
    docker compose -f "$COMPOSE_FILE" --profile firebase down
    docker compose -f "$COMPOSE_FILE" up -d --build
    ;;
  db-only)
    docker compose -f "$COMPOSE_FILE" up -d postgres-virudhunagar redis-virudhunagar
    ;;
  migrate)
    cd "$REPO_ROOT/backend" && python -m alembic upgrade head
    ;;
  seed)
    cd "$REPO_ROOT/backend" && python -m app.cli seed-region --profile virudhunagar_prototype --skip-ml
    ;;
  worker)
    cd "$REPO_ROOT/backend" && python -m app.cli run-platform-worker --interval 2.0
    ;;
  native-backend)
    cd "$REPO_ROOT/backend"
    ENVIRONMENT=development ENABLE_DOCS=true EXPOSE_API_DOCS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
    ;;
  native-frontend)
    cd "$REPO_ROOT/frontend"
    VITE_API_PROXY_TARGET="${VITE_API_PROXY_TARGET:-http://127.0.0.1:8000}" npm run dev -- --host 127.0.0.1 --port 5173
    ;;
  backup-verify)
    cd "$REPO_ROOT/backend" && python scripts/verify_backup_restore.py
    ;;
  status)
    docker compose -f "$COMPOSE_FILE" ps
    ;;
  *)
    echo "Usage: $0 {up|up-firebase|down|restart|db-only|migrate|seed|worker|native-backend|native-frontend|backup-verify|status}"
    exit 1
    ;;
esac
