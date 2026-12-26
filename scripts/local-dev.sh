#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/docker-compose.virudhunagar.yml"
ACTION="${1:-status}"
BACKUP_FILE="${2:-$REPO_ROOT/backend/artifacts/logiflows_local_backup.sql}"

case "$ACTION" in
  up)
    docker compose -f "$COMPOSE_FILE" up -d --build
    ;;
  up-firebase)
    docker compose -f "$COMPOSE_FILE" --profile firebase up -d --build
    ;;
  up-osrm)
    docker compose -f "$COMPOSE_FILE" --profile osrm up -d --build
    ;;
  up-full)
    docker compose -f "$COMPOSE_FILE" --profile full up -d --build
    ;;
  down)
    docker compose -f "$COMPOSE_FILE" --profile firebase --profile osrm down
    ;;
  restart)
    docker compose -f "$COMPOSE_FILE" --profile firebase --profile osrm down
    docker compose -f "$COMPOSE_FILE" up -d --build
    ;;
  restart-backend)
    docker compose -f "$COMPOSE_FILE" restart backend worker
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
  health)
    cd "$REPO_ROOT/backend" && python scripts/verify_local_postgres.py
    ;;
  backup)
    mkdir -p "$(dirname "$BACKUP_FILE")"
    docker compose -f "$COMPOSE_FILE" exec -T postgres-virudhunagar \
      pg_dump -U logiflows_dev -d logiflows_local --no-owner --no-privileges > "$BACKUP_FILE"
    echo "[Backup] Saved $BACKUP_FILE"
    ;;
  restore)
    docker compose -f "$COMPOSE_FILE" exec -T postgres-virudhunagar \
      psql -U logiflows_dev -d logiflows_local < "$BACKUP_FILE"
    ;;
  backup-verify)
    cd "$REPO_ROOT/backend" && python scripts/verify_backup_restore.py
    ;;
  test)
    cd "$REPO_ROOT/backend" && python -m pytest app/tests/test_phase21_local_infrastructure.py
    cd "$REPO_ROOT/frontend" && npx vitest run
    ;;
  status)
    docker compose -f "$COMPOSE_FILE" ps
    ;;
  *)
    echo "Usage: $0 {up|up-firebase|up-osrm|up-full|down|restart|restart-backend|db-only|migrate|seed|worker|native-backend|native-frontend|health|backup|restore|backup-verify|test|status}"
    exit 1
    ;;
esac
