# LogiFlows Phase 21 — Local Docker Compose Setup

## 1. Container Stack (`docker-compose.virudhunagar.yml`)
| Service | Container Name | Port(s) | Profile | Persistence |
|---|---|---|---|---|
| `postgres-virudhunagar` | `logiflows-postgres` | `127.0.0.1:5432` | default | `pgdata_virudhunagar` |
| `redis-virudhunagar` | `logiflows-redis` | `127.0.0.1:6379` | default | ephemeral cache |
| `migration-and-seed` | `logiflows_seed_virudhunagar` | — | default | runs `alembic upgrade head` + seed |
| `backend` | `logiflows-backend` | `127.0.0.1:8000` | default | `local_storage_data` |
| `worker` | `logiflows-worker` | — | default | `local_storage_data` |
| `frontend` | `logiflows-frontend` | `127.0.0.1:5173`, `3000` | default | static nginx bundle |
| `firebase-emulator` | `logiflows-firebase-emulator` | `9099`, `9000`, `4000` | `firebase`, `full` | `firebase.json` |
| `osrm` | `logiflows-osrm` | `127.0.0.1:5000` | `osrm`, `full` | `./deploy/osrm/data` |

## 2. Container Networking Rules
- Inside Docker containers, inter-service URLs use Compose DNS names (`postgres-virudhunagar:5432`, `redis-virudhunagar:6379`, `http://osrm:5000`), never `localhost`.
- All containers include `json-file` log rotation (`max-size: 10m`, `max-file: 3`) and memory resource limits where configured.

## 3. Useful Commands
```powershell
# Default stack (Postgres + Redis + Backend + Worker + Frontend)
.\scripts\local-dev.ps1 up

# Full stack with Firebase Emulator + Self-hosted OSRM
.\scripts\local-dev.ps1 up -WithFirebaseEmulator -WithOsrm

# Restart backend and worker only
.\scripts\local-dev.ps1 restart-backend

# Validate compose YAML without starting containers
docker compose -f docker-compose.virudhunagar.yml --profile firebase --profile osrm config --quiet
```
