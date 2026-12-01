# Employee, Driver & Fleet Vehicle Management Guide

LogiFlows connects staff roles, shift availability, fleet payload classes, and conflict-safe driver allocation across `EmployeesPage`, `VehiclesPage`, and `RoutePlannerPage`.

---

## 1. Employees & Staff Roster (`/employees` — `EmployeesPage.tsx`)

### Extended Fields (`User` Model & API)
- `employee_code`: Company identifier code (e.g., `DEMO-E111`).
- `designation`: Human-readable role title (`Company Administrator`, `Branch Manager`, `Hub Manager`, `Dispatcher`, `Sorting Employee`, `Pickup Employee`, `Delivery Employee`, `Driver`).
- `department`: Functional division (e.g., `Last-Mile Operations`, `Branch Dispatch`).
- `availability_status`: Real-time operational state (`AVAILABLE`, `ON_ROUTE`, `ON_SHIFT`, `OFF_DUTY`, `ON_LEAVE`).
- `shift_start` / `shift_end`: Scheduled working window (`HH:MM:SS`).

### Filtering & Inspection
- `GET /api/v1/employees` supports company-scoped filtering by `branch_id`, `role`, `designation`, `availability_status`, `is_active`, and free-text `search` (`name`, `email`, `employee_code`, `designation`).
- Clicking **Inspect** opens a `DetailDrawer` showing active, completed, and total assigned parcels (`/employees/{id}/dashboard`).

---

## 2. Fleet Vehicles & Categories (`/vehicles` — `VehiclesPage.tsx`)

### Supported Vehicle Types (`VehicleType`)
All 7 courier & cargo classes are supported consistently across ORM (`enums.py`), tariff calculator (`tamil_nadu_company_service.py`), routing speed profiles (`routing/base.py`), and UI filters:
- Two-wheelers: `BIKE`, `MOTORCYCLE`, `SCOOTER`
- Three-wheeler cargo: `THREE_WHEELER`
- Light commercial & heavy linehaul: `VAN`, `MINI_TRUCK`, `TRUCK`

### Live Telemetry Fields on `Vehicle`
- `current_latitude`, `current_longitude`, `last_telemetry_at`
- Joined serialization in `vehicles.py` (`serialize_vehicle`) includes `assigned_driver_name`, `branch_name`, `active_route_id`, and `active_route_code`.

---

## 3. Conflict-Safe Driver Allocation (`POST /api/v1/vehicles/{id}/assign-driver`)

Implemented in `backend/app/services/vehicle_service.py` (`VehicleService.assign_driver`) and exposed via the **Assign Driver** modal in `VehiclesPage.tsx`:
- **Cross-Tenant Guard:** Target driver must exist in the same `organization_id` (`HTTP 404 Not Found` otherwise).
- **Maintenance / Retired Block:** Rejects assignment if vehicle status is `MAINTENANCE` or `RETIRED` (`HTTP 409 Conflict`).
- **Driver Availability Guard:** Rejects drivers whose `availability_status` is `OFF_DUTY` or `ON_LEAVE`, or who are inactive (`HTTP 409 Conflict`).
- **Active Vehicle / Route Conflict Guard:** Rejects assigning a driver already attached to another vehicle or currently executing an active `DISPATCHED` / `IN_PROGRESS` route (`HTTP 409 Conflict`).
- **Unassignment Support:** Passing `employee_id: null` cleanly releases the driver assignment when the vehicle is not mid-route.

---

## 4. Maintenance Toggle Contract Fix

- `PATCH /api/v1/vehicles/{id}/maintenance` uses `VehicleMaintenanceRequest` (`is_in_maintenance: bool`, `notes: str`).
- `frontend/src/api/index.ts` (`vehicleApi.setMaintenance`) matches this schema directly and surfaces `HTTP 409` guards if a vehicle is currently attached to an active route or linehaul manifest.
