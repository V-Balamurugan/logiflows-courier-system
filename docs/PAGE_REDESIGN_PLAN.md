# LogiFlows — Comprehensive Page Redesign Plan

## 1. Scope & Strategy

This document details the transformation of all 18 pages in the LogiFlows web application. Every page will be upgraded from a generic SaaS appearance to a refined, interactive, editorial command center with real backend API bindings, robust role-based access, and zero regressions.

---

## 2. Page-by-Page Transformation Matrix

### 2.1 Operations Dashboard (`frontend/src/pages/DashboardPage.tsx`)
- **Current State**: Basic stat cards with standard icons and plain HTML tables.
- **Transformed Architecture**:
  - **A. Operational Overview Grid**: 4 tactile KPI cards (`Total Parcels`, `In-Transit`, `Out for Delivery`, `Success Rate`) with monospace values and trend badges.
  - **B. Interactive Logistics Workflow (`LogisticsFlow.tsx`)**:
    - Animated visual state machine: `Booking → Pickup → Origin Hub → Linehaul → Destination Hub → Last-Mile → Completed`.
    - Live counts pulled directly from `analyticsApi.getDashboard().status_breakdown`.
    - Clicking any stage filters the parcel list below or opens the dedicated module.
  - **C. Hub Throughput & Branch Workload**: Visual comparison bars and completion percentages for operating branches.
  - **D. Live Operational Activity Feed**: Recent custody scans, route dispatches, and parcel bookings with timestamps and tracking shortcuts.

### 2.2 Route Optimization Workbench (`frontend/src/pages/RoutesPage.tsx`)
- **Current State**: Phase 15 split-screen workbench with Leaflet map, allocation drawer, and low-confidence override.
- **Transformed Architecture**:
  - Warm editorial map frame with high-contrast numbered route stop badges (`01`, `02`, ...).
  - Stop sequence timeline with manual drag-and-drop or reorder controls.
  - Provider indicator badge: `Road Network (ORS/OSRM)` vs `Local Fallback (Estimated, No road geometry)`.
  - Allocation recommendation cards with explainable driver and vehicle scoring (`routeApi.getAllocationRecommendations`).
  - Real-time driver telemetry marker with pulse animation on active routes.

### 2.3 Parcel Management & Lifecycle (`ParcelsPage.tsx` & `ParcelDetailPage.tsx`)
- **Current State**: Standard list table and basic detail page.
- **Transformed Architecture**:
  - **ParcelsPage**:
    - Filter toolbar with search, status pills (`BOOKED`, `PICKED_UP`, `IN_TRANSIT`, `DELIVERED`, `FAILED`), and branch selection.
    - Interactive quick-preview drawer on row click showing custody chain and recipient details without page reload.
  - **ParcelDetailPage**:
    - **Interactive Lifecycle Diagram**: Visual progression showing current stage, elapsed time per hop, and physical branch locations.
    - **QR Custody Verification Log**: Cryptographic hash integrity indicator and chronological timeline of handovers.
    - Quick actions: Download shipping label PDF, cancel shipment, or re-route where authorized.

### 2.4 Public & Authenticated Tracking (`PublicTrackingPage.tsx`)
- **Current State**: Public tracking input and basic step progress bar.
- **Transformed Architecture**:
  - High-impact journey tracker with zero-PII sanitization for public access (no private phone numbers or driver coordinates).
  - Animated progress indicator showing parcel position between origin and destination hubs.
  - Live milestone timeline with branch handovers and timestamp logging.
  - Live SSE connection link where active (`/api/v1/tracking/live/{tracking_number}`).

### 2.5 Linehaul Management (`frontend/src/pages/LinehaulPage.tsx`)
- **Current State**: Three tabbed lists (Manifests, Bags, Discrepancies) with modals.
- **Transformed Architecture**:
  - **Branch-to-Branch Network Canvas**: Interactive schematic showing active linehaul routes between hubs with directional transfer flow.
  - Tabbed operational controls:
    1. **Consolidation Bags**: Bag creation, parcel attachment, seal number tracking, and debagging.
    2. **Linehaul Manifests**: Multi-bag/parcel manifests, dispatch with vehicle/driver, and receiving at destination.
    3. **Reconciliation & Discrepancies**: Interactive reconciliation modal to flag damaged, missing, or excess parcels with severity badges.

### 2.6 QR Custody Scanner (`frontend/src/pages/QRScannerPage.tsx`)
- **Current State**: HTML5 video camera scanner and manual tracking number input.
- **Transformed Architecture**:
  - Tactile viewfinder interface with precision targeting reticle and scan pulse.
  - Instant custody event dispatch: `PICKUP_FROM_CUSTOMER`, `BRANCH_INBOUND`, `LOADED_ON_VEHICLE`, `DELIVERED_TO_RECIPIENT`.
  - Verified chain confirmation card showing previous custody holder and tamper-evident status.

### 2.7 Branch Network Management (`frontend/src/pages/BranchesPage.tsx`)
- **Current State**: Simple grid of branch cards.
- **Transformed Architecture**:
  - Interactive Hub Network Map & Tree showing headquarters, regional distribution centers, and local pickup branches.
  - Operational health metrics per branch: Active employee count, vehicle fleet capacity, and daily parcel throughput.
  - Full CRUD modal with validation and city filters.

### 2.8 Workforce & Employee Management (`frontend/src/pages/EmployeesPage.tsx`)
- **Current State**: Basic user list table.
- **Transformed Architecture**:
  - Visual workload distribution: Active drivers on route vs available standby staff.
  - Employee performance card: Deliveries completed, assigned branch, and contact details.
  - Secure invitation workflow (`employeeApi.invite`) with role-based restrictions.

### 2.9 Fleet & Vehicle Management (`frontend/src/pages/VehiclesPage.tsx`)
- **Current State**: Vehicle list with maintenance toggle.
- **Transformed Architecture**:
  - Fleet capacity utilization gauge (weight in kg and volume in cbm).
  - Maintenance status drawer with maintenance reason logging and branch assignment.
  - Real-time availability indicator (`AVAILABLE`, `IN_USE`, `MAINTENANCE`).

### 2.10 Assignments & Dispatch (`frontend/src/pages/AssignmentsPage.tsx`)
- **Current State**: Delivery assignment list with status updater.
- **Transformed Architecture**:
  - Dispatch board pairing pending parcels with eligible delivery agents and vehicles.
  - One-click dispatch suggestions (`assignmentApi.getSuggestions`).

### 2.11 Customer Parcel Booking (`frontend/src/pages/BookParcelPage.tsx`)
- **Current State**: Standard multi-field form.
- **Transformed Architecture**:
  - Step-by-step interactive shipping calculator:
    - Step 1: Package Dimensions, Weight & Service Type (Standard, Express, Overnight).
    - Step 2: Origin & Destination Branch Routing.
    - Step 3: Instant Live Quote & Fare Breakdown (Base rate, volumetric weight, insurance).
    - Step 4: Confirmation with Instant PDF Shipping Label Download.

### 2.12 Analytics & Reporting (`frontend/src/pages/ReportsPage.tsx`)
- **Current State**: Basic table and CSV export button.
- **Transformed Architecture**:
  - Interactive performance metrics: Delivery success rate, on-time performance, and volume by service type.
  - Date and status range filters with instant CSV export (`analyticsApi.exportCsv`).

### 2.13 Customer Profile & Public Pages (`ProfilePage.tsx`, `LandingPage.tsx`, `LoginPage.tsx`, `RegisterPage.tsx`)
- **Transformed Architecture**:
  - **LandingPage**: Premium editorial hero, interactive demo parcel tracker, feature highlights, and clear login/registration calls to action.
  - **LoginPage / RegisterPage**: Clean editorial login card with paper surface styling, keyboard-accessible inputs, and role descriptions.
  - **ProfilePage**: Account security, password update, and organization profile.

---

## 3. Staged Implementation Roadmap

- **STAGE 1**: Design tokens, CSS variables, typography, theme context (Light Paper / Dark Charcoal), and AppShell layout.
- **STAGE 2**: Core reusable component library (`StatusBadge`, `MetricCard`, `DataTable`, `DetailDrawer`, `TabNav`).
- **STAGE 3**: Operations Dashboard with `LogisticsFlow` interactive state machine.
- **STAGE 4**: Branch, Employee, and Vehicle/Fleet management.
- **STAGE 5**: Parcel management and interactive `ParcelLifecycle` diagram.
- **STAGE 6**: Route Optimizer workbench with Leaflet map, allocation drawer, and telemetry.
- **STAGE 7**: QR Custody scanning and Linehaul transfer network.
- **STAGE 8**: Analytics, Reports, and System Administration.
- **STAGE 9**: Mobile responsiveness, keyboard accessibility, and theme toggle.
- **STAGE 10**: Vitest and Playwright test verification.
