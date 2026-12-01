# Phase 15 Demonstration & Walkthrough Guide

This guide describes how to set up, seed, demonstrate, and verify the complete Tamil Nadu Company-Based Logistics & Route Optimization workflow.

---

## 1. Environment Preparation & Seeding

1. Apply database migrations and verify zero schema drift:
   ```powershell
   cd backend
   .\venv\Scripts\alembic.exe upgrade head
   .\venv\Scripts\alembic.exe check
   ```
2. Import/seed baseline data and deterministic Tamil Nadu demo networks (`environments != production` only):
   ```powershell
   .\venv\Scripts\python.exe -m app.cli seed-demo
   ```
   Optional configurable seeding for custom network sizes:
   ```powershell
   .\venv\Scripts\python.exe -m app.cli seed-demo-tn --companies 4 --branches 2 --hubs 1 --employees 2 --vehicles 2 --shipments 8
   ```
   This seeds 4 Courier-company demo tenants (`TN-DEMO-01..04`, with the 4th intentionally hub-optional), `[DEMO HUB]` terminals, `[DEMO BRANCH]` offices, fictional employees, `TNDEMO...` vehicles across all 7 vehicle types, `LF-TN-DEMO-001..008` consignments, and an active `RTE-TN-DEMO-001` dispatch route without touching `is_demo = False` operational records or inflating the `2,238` CSV master table.

---

## 2. Demo Credentials

| Role | Email | Password | Scope |
|---|---|---|---|
| **Super Admin** | `superadmin@logiflows.com` | `SuperAdmin@LogiFlows2026!` | Switch freely across all authorized companies via the Navbar Company Selector |
| **Org Admin** | `orgadmin@logiflows.com` | `OrgAdmin@123` | Company-locked tenant administration |
| **Branch Manager** | `manager.mumbai@logiflows.com` | `Manager@123` | Branch dispatch, driver allocation, linehaul |
| **Delivery Agent** | `agent.rahul@logiflows.com` | `Agent@123` | Driver tracking & POD updates |
| **Customer** | `customer@example.com` | `Customer@123` | Consignment booking & self-tracking |

---

## 3. Recommended Live Demonstration Flow

1. **Login Screen (`/login`):** Showcase the light blue responsive layout and Tamil Nadu corridor graphic, signing in as **Super Admin** to demonstrate multi-company governance.
2. **Company Selector & Overview (`/dashboard`):** Switch to a Tamil Nadu `TN-DEMO-01` courier company from the top Header selector. Observe instant KPI, map, and Active Deliveries updates.
3. **2,238 Company Directory (`/logistics-companies`):** Filter by `Courier` / Chennai / Madurai, highlight `Demo GPS Location` provenance labels, and send Origin/Destination pairs directly to Route Planner.
4. **Regional Hubs & Spoke Topology (`/branch-hubs` & `/branches`):** Inspect `[DEMO HUB]` terminals, connected branches, animated linehaul links, standalone hub-optional branches, and the 5-tab facility DetailDrawer. Switch to the 4th demo company (`TN-DEMO-04`) to prove hub-optional direct branches render without errors.
5. **Employees & Conflict-Safe Fleet (`/employees` & `/vehicles`):** Filter by designation (`Driver`), open the `Assign Driver` modal on a `TNDEMO...` vehicle, and demonstrate HTTP `409` duplicate/maintenance conflict protection.
6. **Shipment Lifecycle (`/parcels/LF-TN-DEMO-003`):** Show the real-time stage progression (`Booked` $\rightarrow$ `Origin Branch` $\rightarrow$ `Sorting Hub` $\rightarrow$ `In Transit` $\rightarrow$ `Delivered`) and cryptographic QR custody audit modal.
7. **Route Planner & Live Tracking (`/route-planner` & `/live-tracking`):** Select a Fleet Unit, compute an OSRM/Local route across Tamil Nadu companies, compare distance/time/tariff, start the trip, and replay Demo Mode telemetry with smooth marker glide and automatic off-route recalculation.
