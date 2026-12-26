# LogiFlows Global Limited — Release Candidate Acceptance Checklist

## Security & Credentials Gate
- [x] `backend/scripts/secret_scan.py` returns `0` findings across repo source, templates, and Compose files.
- [x] `docker-compose.prod.yml` uses mandatory `${VAR:?...}` parameters with zero default DB, Redis, JWT, or n8n passwords.
- [x] `ENVIRONMENT=production` fails fast on default/short `SECRET_KEY`, wildcard `CORS_ORIGINS`, SQLite, weak DB credentials, `EXPOSE_TEST_OTP=true`, or enabled demo/simulation flags.
- [x] `init_production_db` and CLI `init-prod-admin` enforce unique `>= 14`-character admin password and never seed demonstration branches, vehicles, or parcels.
- [x] Shared demo commands (`seed-demo`, `seed-tn`, `import-tn-ecosystem`, `reset-demo-passwords`) refuse `ENVIRONMENT=production`.
- [x] Frontend quick-login presets & Demo GPS tools gated out of production bundles (`VITE_ENABLE_DEMO_CREDENTIALS=false`, `VITE_ENABLE_DEMO_FEATURES=false`).
- [x] `tokens_valid_after` validated on both access AND refresh token endpoints.
- [x] Structured logging scrubs JWT bearer tokens, passwords, and OTP values.

## Infrastructure, Database & Resilience Gate
- [x] Multi-stage Dockerfiles (`backend/Dockerfile` non-root `appuser`, `frontend/Dockerfile` Node 22 build + Nginx 1.27 SPA).
- [x] `docker-compose.prod.yml` + `docker-compose.staging.yml` keep PostgreSQL, Redis, backend, worker, n8n, Prometheus, and Grafana off public ports; only Nginx reverse proxy exposes HTTP `80` -> `301` HTTPS `443`.
- [x] Nginx reverse proxy (`deploy/nginx/nginx.prod.conf` / `nginx.staging.conf`) disables buffering on SSE streams and applies HSTS + CSP + rate limiting.
- [x] PostgreSQL 16 concurrency tests & Alembic `check` executed in GitHub Actions against live PostgreSQL 16 service.
- [x] Durable PostgreSQL-backed `DispatchJob` worker + Redis Pub/Sub multi-instance SSE listener + atomic `GETDEL` stream tokens implemented.
- [ ] Remote staging/production Ubuntu host + domain TLS deployment executed (blocked externally until owner provides VPS IP, domain DNS, SSH keys, and SMTP/SMS provider keys).
- [ ] Isolated `pg_dump` + `restore_postgres.sh` drill executed on live PostgreSQL 16 staging host during initial server bring-up.
