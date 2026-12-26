# Phase 19 — Oracle Cloud Always Free (Optional ARM64 Alternative)

**Deployment Stack:** [`deploy/oracle/docker-compose.oracle.yml`](../deploy/oracle/docker-compose.oracle.yml) & [`deploy/oracle/nginx.conf`](../deploy/oracle/nginx.conf)  
**Target VM Shape:** Oracle Cloud Infrastructure (OCI) Ampere A1 Compute (`VM.Standard.A1.Flex`, Always Free tier up to 4 ARM64 OCPUs / 24 GB RAM / 200 GB block storage across tenancy)

---

## 1. When to Choose Oracle Cloud Over Render Free

Choose Oracle Cloud Always Free instead of Render Free if any of the following conditions apply:
1. Cold-start latency after 15 minutes of inactivity (30–60s on Render Free) is unacceptable during evaluation or pilot operations.
2. Continuous 24/7 GPFD automatic dispatch (`DispatchWorker`) or scheduled `MLWorker` retraining must run inside the cloud VM rather than an external Ubuntu workstation.
3. Heavy concurrent VRP/ML memory pressure (e.g., batch ML training + multi-stop OR-Tools VRP simultaneously) exceeds Render Free's 512 MB cap.

---

## 2. Container Topology (`docker-compose.oracle.yml`)

Validated locally via `docker compose -f deploy/oracle/docker-compose.oracle.yml --env-file .env.hybrid-cloud.example config -q`:
1. **`migration`**: Runs `alembic upgrade head` once cleanly against external **Neon PostgreSQL** before app startup (`restart: "no"`).
2. **`backend`**: FastAPI API server (`--workers 2`, `1536M` memory cap, `/health` check) connected to Neon (`serverless_nullpool`) and Firebase Spark.
3. **`worker`**: Always-on `python -m app.cli run-platform-worker --interval 2.0` container (`1024M` cap) draining `DomainOutboxEvent`, notifications, GPFD waves, and ML monitoring jobs continuously (`BACKGROUND_WORKER_MODE=external_worker`).
4. **`nginx`**: `nginx:1.27-alpine` TLS reverse proxy (`deploy/oracle/nginx.conf`) enforcing HSTS, `X-Frame-Options: DENY`, auth/API rate limits, and unbuffered SSE streaming (`proxy_read_timeout 3600s`).

---

## 3. Published Quotas & Operational Caveats

- **Regional Capacity Limits:** Free-tier `VM.Standard.A1.Flex` capacity varies by OCI home region and may temporarily return out-of-capacity errors during VM creation.
- **Idle Reclamation Rule (A1 Shapes):** OCI may reclaim Always Free compute instances if over any **continuous 7-day rolling window**, CPU p95 < 20% **AND** network p95 < 20% **AND** memory p95 < 20% (checked simultaneously across metrics). Keep legitimate operational metrics or switch back to Render Free if the instance sits completely unused between academic semesters.
- **Deployment Scope Status:** Validated locally (`docker compose config -q`); live OCI provisioning is **not executed** in this workspace (requires owner OCI tenancy and TLS domain/certificates).
