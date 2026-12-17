# LogiFlows Global Limited — Production Deployment Guide (Ubuntu Linux & Windows Dev)

## 1. Architecture Summary

In production (`docker-compose.prod.yml`), only the `reverse-proxy` Nginx container exposes public ports `80` and `443`:
- `reverse-proxy` (`nginx:1.27-alpine`) -> terminates TLS, enforces HSTS/CSP security headers, routes `/api/` + `/health` + `/ready` + SSE streams to `backend`, and serves static React bundles from `frontend`.
- `backend` (`uvicorn` multi-worker FastAPI container, non-root `appuser`) + `worker` (`python -m app.cli run-dispatch-worker`, honors `LOGISTICS_WORKFLOW_MODE=manual`).
- `migration` (one-shot `alembic upgrade head` job running before `backend` starts).
- `postgres` (`postgres:16-alpine` on `internal-net`), `redis` (`redis:7-alpine` on `internal-net`), `backup` (daily verified `pg_dump` sidecar).

---

## 2. Ubuntu 24.04 LTS / 22.04 LTS Server Setup

### Step 1: System Hardening & Firewall
```bash
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ufw curl gnupg ca-certificates git
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
```

### Step 2: Non-Root Deploy User & Docker Engine + Compose v2
```bash
sudo adduser --disabled-password --gecos "" logiflows
sudo usermod -aG sudo logiflows

curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker logiflows
sudo systemctl enable --now docker
docker compose version
```

### Step 3: Clone Release Candidate & Prepare Environment
```bash
sudo mkdir -p /opt/logiflows && sudo chown logiflows:logiflows /opt/logiflows
su - logiflows
git clone https://github.com/V-Balamurugan/logiflows-courier-system.git /opt/logiflows
cd /opt/logiflows
git checkout release/v1.0.0-rc.1

# Ensure Phase 16 ML persistent artifact storage is enabled (docker-compose.prod.yml mounts ml_artifacts_prod):
# ML_ENABLED=true
# ML_SYNTHETIC_TRAINING_ALLOWED=false
# ML_ARTIFACT_DIR=/var/lib/logiflows/ml_artifacts

cp .env.production.example .env.production
# Generate secrets (>= 48 chars):
openssl rand -hex 32
chmod 600 .env.production
```
Edit `.env.production` with actual PostgreSQL password, Redis password, domain `CORS_ORIGINS`, `SECRET_KEY`, SMTP/SMS credentials, and unique `FIRST_SUPERADMIN_EMAIL` / `FIRST_SUPERADMIN_PASSWORD`.

### Step 4: DNS & Let's Encrypt TLS Certificates
Point DNS `A` record (`your-domain.example`) to the Ubuntu server IP, issue certificates into `./deploy/certs/fullchain.pem` and `./deploy/certs/privkey.pem` (via Certbot standalone before starting Nginx, or `--webroot` after), and configure systemd/cron auto-renewal + `docker compose -f docker-compose.prod.yml exec reverse-proxy nginx -s reload`.

### Step 5: Database Migration, Start Stack & Provision Admin
```bash
set -a && source .env.production && set +a
docker compose -f docker-compose.prod.yml up -d postgres redis
docker compose -f docker-compose.prod.yml run --rm migration
docker compose -f docker-compose.prod.yml up -d backend worker frontend reverse-proxy backup

# Provision initial unique Super Admin (rejects weak/demo passwords)
docker compose -f docker-compose.prod.yml exec backend \
  python -m app.cli init-prod-admin --email admin@your-domain.example --password "<UNIQUE_STRONG_PASSWORD_MIN_14_CHARS>"
```

### Step 6: Health Verification
```bash
curl -f https://your-domain.example/health
curl -f https://your-domain.example/ready
```

---

## 3. Safe Upgrades & Rollback

1. Back up database immediately: `docker compose -f docker-compose.prod.yml exec backup /bin/sh /usr/local/bin/backup_postgres.sh`
2. Pull immutable release image / commit tag, check migrations (`alembic history`), run `migration`, then rolling restart `backend worker frontend`.
3. To roll back code, redeploy the prior immutable image tag. Never assume code rollback automatically reverses schema migrations; restore pre-upgrade `pg_dump` archive if a migration was destructive.

---

## 4. Windows Local Development Setup

```powershell
git checkout release/v1.0.0-rc.1

# Ensure Phase 16 ML persistent artifact storage is enabled (docker-compose.prod.yml mounts ml_artifacts_prod):
# ML_ENABLED=true
# ML_SYNTHETIC_TRAINING_ALLOWED=false
# ML_ARTIFACT_DIR=/var/lib/logiflows/ml_artifacts
copy .env.development.example .env
cd backend
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe -m app.cli seed-demo
.\venv\Scripts\python.exe -m app.cli reset-demo-passwords --password Logi@123
.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```
In a second terminal:
```powershell
cd frontend
npm ci
npm run dev
```
