# LogiFlows Global Limited — Staging Deployment & Verification Runbook

## 1. Staging Purpose & Environment Isolation

Staging (`docker-compose.prod.yml` + `docker-compose.staging.yml` + `.env.staging`) validates `release/v1.0.0-rc.1` on production-identical infrastructure (PostgreSQL 16, Redis 7, Nginx TLS, non-root workers, disabled dev quick-login presets) with `LOGISTICS_WORKFLOW_MODE=manual` before any production cutover.

---

## 2. Deployment Commands (Ubuntu Staging Host)

```bash
set -a && source .env.staging && set +a
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml pull || true
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml build
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml up -d postgres redis
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml run --rm migration
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml up -d backend worker frontend reverse-proxy backup

curl -sf https://staging.your-domain.example/health
curl -sf https://staging.your-domain.example/ready
docker compose -f docker-compose.prod.yml -f docker-compose.staging.yml exec backend python -m app.cli ml-monitor
```

---

## 3. Mandatory Manual Workflow Staging Sign-Off Sequence

Verify every operation interactively over HTTPS before activating any auto-dispatch flags:
1. Log in as individual customer account -> book intercity parcel (`BOOKED`, `PENDING_REVIEW`).
2. Log in as origin Branch Manager -> verify company/branch names -> confirm booking review & branch plan (`APPROVED`).
3. Filter eligible delivery agents -> manually assign pickup agent & vehicle -> verify notification delivery.
4. Log in on mobile browser as assigned Delivery Agent -> verify assignment notification, **Accept Assignment**, GPS permission, **Start Navigation to Sender**, **I Have Reached the Pickup Location**, **Scan Parcel QR**, **I Have Picked Up the Parcel**, **Start Delivery to Branch**, **I Have Reached the Branch**, **Hand Over Parcel to Branch**.
5. Log in as Origin Manager -> scan incoming handover QR (`AT_ORIGIN_BRANCH`) -> **Confirm Sort QR** (`SORTED`) -> create manual **Linehaul Manifest** allocating vehicle & driver -> verify itemized loading QR -> Driver **Accept Run** -> **Start Transportation** -> mark arrival -> Destination Manager reconciles inward cargo (`AT_DESTINATION_BRANCH`).
6. Destination Manager manually assigns Last-Mile agent -> agent accepts & initiates delivery verification -> Receiver scans QR/link, enters private 6-digit OTP, and signs touchscreen POD canvas -> `DELIVERED` verified on public tracker and cryptographic custody audit.
