# LogiFlows Smart Parcel System — System Architecture

## 1. High-Level Layered Architecture

LogiFlows uses a modular monolith backend (FastAPI + SQLAlchemy 2.x + Pydantic + Alembic) paired with a typed React 19 + TypeScript + Vite SPA, supporting hybrid real-time events (Redis/SSE + optional Firebase RTDB/FCM), spatial routing (OSRM/OpenRouteService/OR-Tools with pure-Python Virudhunagar fallback), and CPU-first scikit-learn ETA/delay prediction.

```mermaid
flowchart LR
    User["Customer / Staff Browser (React 19 + Vite + Leaflet)"] -->|"/api/v1 (HTTP/SSE)"| Proxy["Vite Proxy (:5173) / Nginx (:3000)"]
    Proxy --> API["FastAPI App (backend/app/main.py)"]
    API --> Routers["API Routers (32 modules under /api/v1)"]
    Routers --> Services["Domain Services (Lifecycle, IELOE, GPFD, Finance, Warehouse, Workforce, Support)"]
    Services --> DB[("PostgreSQL 16 / SQLite + Alembic Head 8d9e0f1a2b3c")]
    Services --> Outbox["DomainOutboxEvent + PlatformWorker"]
    Outbox --> SSE["NotificationHub / SSE Stream + Optional FCM"]
    Services --> Routing["Graph Solvers + OSRM / ORS / OR-Tools"]
    Services --> ML["ML Delay & ETA Pipeline (backend/app/ml)"]
```

---

## 2. Backend Module Layout (`backend/app/`)

| Layer | Directory / Key Modules | Responsibility |
|---|---|---|
| Entrypoint & Config | `main.py`, `core/config.py`, `core/exceptions.py`, `core/security.py` | FastAPI factory, security/CSP headers, Swagger toggle (`ENABLE_DOCS`), structured errors (`error_code`, `request_id`), JWT & password hashing |
| Persistence | `database/session.py`, `models/*`, `alembic/versions/*` | SQLAlchemy models (`customer_ops.py`, `operations_extended.py`, `analytics_bi.py`, `dispatch_network.py`, `finance.py`, etc.) |
| Routers | `routers/*` | REST controllers: `parcels`, `lifecycle`, `orchestration`, `linehaul`, `custody`, `delivery_confirmation`, `finance`, `analytics`, `operations_extended`, `workforce_support`, `regions`, `users`, `auth` |
| Core Engines | `services/lifecycle_service.py`, `services/gpfd/*`, `services/routing/*`, `services/finance/*`, `services/analytics/*`, `services/operations_extended_service.py`, `services/workforce_support_service.py` | State machine enforcement, 15m GPFD dispatch, Hub FFD & graph solvers, GST billing & double-entry ledger, BI exports (`.csv`, `.pdf`, `.xlsx`), Warehouse/NDR/Returns/Incidents/Workforce/Fleet/Control Tower |

---

## 3. Frontend Architecture (`frontend/src/`)

- **API Client (`api/`):** Shared Axios client (`client.ts`), structured error helpers (`errors.ts`), domain API modules (`auth.ts`, `parcels.ts`, `routes.ts`, `dispatch.ts`, `platform.ts`, `regions.ts`, `phase20.ts`), re-exported from `api/index.ts`.
- **Pages & Workspaces (`pages/`):** Role-protected views via `AppRoutes.tsx` and `Sidebar.tsx`, including `ControlTowerPage.tsx`, `ParcelDetailPage.tsx` (w/ `ConsignmentIntelligenceTabs.tsx`), `WarehouseOperationsPage.tsx`, `ReturnsAndNdrPage.tsx`, `SupportCenterPage.tsx`, `WorkforceFleetSlaPage.tsx`, `BulkBookingPage.tsx`, `ReportsInsightsPage.tsx`, `DriverModePage.tsx`, `FinanceWorkspacePage.tsx`.
- **Design System:** Midnight Black (`#030407`), Electric Cobalt Blue (`#1558C9`), and Acid Lime (`#D4FF24`) CSS tokens in `frontend/src/styles/tokens.css`.
