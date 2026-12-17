# Virudhunagar Prototype Demonstration Guide

## Quick Startup (Isolated Virudhunagar Docker Stack)

```bash
cp .env.virudhunagar.example .env
docker compose -f docker-compose.virudhunagar.yml up --build
```

Or locally without Docker (PostgreSQL 16 or SQLite):

```bash
cd backend
alembic upgrade head
python -m app.cli seed-region --profile virudhunagar_prototype --skip-ml
python -m uvicorn app.main:app --reload
```

In a second terminal:
```bash
cd frontend
npm run dev
```

---

## Demonstration Accounts (Development / Demo Only — Password `Logi@123`)

| Persona | Email | Role | Organization Scope |
|---|---|---|---|
| Platform Super Admin | `superadmin@logiflows.com` | `SUPER_ADMIN` | All 3 demo companies + Region Expansion |
| Express Company Admin | `lf-exp.admin@vnr-demo.logiflows.example` | `ORG_ADMIN` | LogiFlows Express (`LF-EXP`) |
| Sivakasi Branch Manager | `lf-exp.bm2@vnr-demo.logiflows.example` | `BRANCH_MANAGER` | Express Sivakasi Branch (`EXP-SVK-BR01`) |
| Field Pickup/Delivery Agent | `lf-exp.agent1@vnr-demo.logiflows.example` | `DELIVERY_AGENT` | Virudhunagar / Sivakasi Corridor |
| Customer (Virudhunagar) | `vnr.customer01@customer-demo.logiflows.example` | `CUSTOMER` | Virudhunagar Citizen Demo Account |

---

## Walkthrough Checklist for Evaluators

1. **Homepage (`/`):** Show plain-language 6-step explanation, EN/TA language toggle, Virudhunagar 11 supported locations pills, and test Live Serviceability Checker (`626123` Sivakasi = Serviceable vs `Madurai` = Future Release guidance).
2. **Book Parcel (`/book-parcel`):** Observe Leaflet map focused cleanly on Virudhunagar's OSM polygon (`EPSG:4326`), lock official GST quotation, and confirm outside-district pins display clear serviceability guidance.
3. **Manual Operational Workflow (`/dashboard`, `/parcels`, `/assignments`, `/driver`):** Approve booking -> assign Sivakasi agent -> complete QR pickup verification & delivery confirmation -> verify GST invoice & double-entry ledger balance (`/billing-intelligence`).
4. **Future Expansion Preview (`/system-health`):** Inspect Virudhunagar active region & Madurai (`2,000` verified vertices) ready for 1-click activation without code changes.
