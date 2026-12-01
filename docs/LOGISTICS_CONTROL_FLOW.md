# Operational Logistics Control Flow

LogiFlows streamlines Tamil Nadu courier operations around connected real-world entities and three simplified navigation sections.

---

## 1. Navigation Architecture (`Sidebar.tsx` & `Navbar.tsx`)

### Sidebar Structure
1. **WORKSPACE**
   - `Overview` (`/dashboard`): Selected company banner, resource summary, 4 operational KPIs (`Active Shipments`, `Vehicles on Route`, `Pending Deliveries`, `Delivered Today`), Live TN Fleet Map, 4 Quick Actions, and Active Deliveries.
   - `Shipments` (`/parcels`): Status filter tabs (`All`, `In Transit`, `Delivered`, `Exceptions`), `Book Parcel`, `QR Custody`, `Linehaul Transfers`, and inline `ShipmentLifecycle`.
   - `Route Planner` (`/route-planner`): 30% planning panel (Company dataset origin/destination search, optional Company Fleet Unit selector, 7 vehicle categories, Fastest/Shortest objective) + 70% interactive Tamil Nadu map.
   - `Live Tracking` (`/live-tracking`): Active TN dispatches, Demo Mode vs Authorized GPS live simulation, off-route deviation alert, and auto-reroute recalculation.
   - `Route History` (`/route-history`): Company-scoped audit of completed and cancelled routes.
2. **COMPANY OPERATIONS**
   - `Logistics Companies` (`/logistics-companies`): Searchable 2,238 Tamil Nadu company registry (sorted `Courier` first, city/category filters, `Demo GPS Location` disclosure, `View on Map` & `Use in Route Planner`).
   - `Branches` (`/branches`): Facility cards + 5-tab `DetailDrawer` (`Overview`, `Employees`, `Vehicles`, `Shipments`, `Connected Hub`).
   - `Branch Hubs` (`/branch-hubs`): Hub-and-spoke network view, active transfer streams, standalone direct branches, and Tamil Nadu map toggle.
   - `Employees` (`/employees`): Filterable staff roster + workload drawer.
   - `Vehicles` (`/vehicles`): 7 vehicle categories, conflict-safe `Assign Driver` workflow, maintenance guard, and direct `/live-tracking` links.
3. **ADMINISTRATION**
   - `Settings` (`/profile`): Account profile, role badge, and security settings.

### Clutter Removed from Core Workspace
Legacy duplicate navigation items (`Customers`, `Reports & Export`) and synthetic mock widgets were removed from the default operator sidebar so every visible element directly serves courier operations.

---

## 2. End-to-End Operational Flow

1. **Select Company & Branch Context:** `SUPER_ADMIN` selects an authorized company (and optional branch) in the Header (`CompanyContext`); `ORG_ADMIN` and `BRANCH_MANAGER` operate scoped cleanly to their assigned tenant.
2. **Configure Hub & Branch Topology:** Create regional hubs (`/branch-hubs`) or standalone direct branches (`/branches`), linking local branches to suggested nearest road-matrix hubs.
3. **Staff & Fleet Readiness:** Onboard dispatchers/drivers (`/employees`), register vehicles (`/vehicles`), and bind drivers using `POST /vehicles/{id}/assign-driver` conflict validation.
4. **Book & Track Custody:** Book shipments (`/book-parcel`), generate QR labels, scan handovers (`/qr-scanner`), consolidate bags/linehaul (`/linehaul`), and inspect animated progress (`ShipmentLifecycle` on `/parcels/:trackingNumber`).
5. **Optimize & Execute Routes:** Select source/destination Tamil Nadu hubs and fleet vehicle on `/route-planner`, review OSRM/Local alternatives and cost estimates, and launch `/live-tracking` to monitor live movement, deviation rerouting, and POD delivery completion.
