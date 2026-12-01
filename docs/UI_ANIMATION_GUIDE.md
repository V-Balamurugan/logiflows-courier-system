# UI Design System & Motion Architecture Guide

LogiFlows Phase 15 pairs a clean light-first engineering interface (`#2563EB` primary accent, `#F8FAFC` / `#FFFFFF` surfaces, subtle Slate borders) with functional, accessible animations that communicate state transitions without blocking operator workflows.

---

## 1. Visual Theme Tokens

- **Primary Action & Active Navigation:** Blue `#2563EB` (`blue-600`, light surface tint `blue-50`).
- **Workspace Surfaces:** `#F8FAFC` canvas background (`slate-50`), `#FFFFFF` cards & headers with `1px` `slate-200` borders.
- **Status Palette:** Emerald (`emerald-600`) for delivered/healthy states, Amber (`amber-600`) for delays/demo badges, Red (`red-600`) for exceptions/failures, Slate (`slate-500/700`) for neutral metadata.

---

## 2. Shared Motion Constants & Reduced Motion Hook

Defined in `frontend/src/lib/motion.ts`:

```ts
export const MOTION_DURATION = {
  buttonMs: 120,
  hoverMs: 180,
  sidebarMs: 220,
  modalMs: 250,
  pageMs: 250,
  routeRevealMs: 420,
} as const;

export const MOTION_EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';
```

- `useReducedMotion()` observes `(prefers-reduced-motion: reduce)` live in the browser and degrades safely in SSR/Vitest.
- When reduced motion is active (`prefers-reduced-motion: reduce` in `frontend/src/index.css`), panel reveals, SVG dash flows, and marker glide intervals become instantaneous or disabled.

---

## 3. CSS Animation Primitives (`frontend/src/index.css`)

| Class | Animation Purpose | Used In |
|---|---|---|
| `.lf-panel-enter` | 240ms vertical translate (`6px` to `0`) + fade entrance | `DashboardPage`, `BranchesPage`, `BranchHubsPage`, `EmployeesPage`, `VehiclesPage`, `ShipmentLifecycle` |
| `.lf-route-reveal` | Smooth SVG `stroke-dashoffset` draw reveal on polyline render | `TamilNaduMap` optimized `#2563eb` polyline, `LoginPage` Tamil Nadu corridor motif |
| `.lf-transfer-flow` | Subtle animated dash flow between hubs and local branches | `BranchHubsPage` active `LinehaulManifest` links, `LoginPage` transit corridor |
| `.lf-skeleton` | Smooth light linear-gradient shimmer for loading placeholders | Dashboard KPIs, facility cards, tables, and Route Planner optimization bar |

---

## 4. Data-Driven Motion Components

- **`ShipmentLifecycle.tsx`:** Progresses smoothly across real backend milestone stages (`Booked` $\rightarrow$ `Origin Branch` $\rightarrow$ `Sorting Hub` $\rightarrow$ `In Transit` $\rightarrow$ `Dest Branch` $\rightarrow$ `Out for Delivery` $\rightarrow$ `Delivered`). Automatically omits `Sorting Hub` when `origin_branch_id === dest_branch_id` and no hub scan occurred, and halts progress cleanly at the furthest verified stage when a shipment is `ON_HOLD` or `DELIVERY_FAILED`.
- **`TamilNaduMap.tsx`:** Uses request-animation-frame easing (disabled when `useReducedMotion()` is true) to interpolate live vehicle markers smoothly between GPS coordinates without jumping, and reveals OSRM road geometry in `#2563eb`.
- **`LoginPage.tsx`:** Displays a clean left authentication panel beside a Tamil Nadu courier corridor SVG graphic linking Chennai, Salem, Coimbatore, Trichy, and Madurai hubs.
