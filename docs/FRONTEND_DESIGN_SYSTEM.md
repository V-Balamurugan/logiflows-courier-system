# LogiFlows Frontend Design System & Light-Theme Guidelines

## 1. Architectural Overview
The LogiFlows frontend has been completely re-architected into a **100% light-theme-only**, editorial logistics management interface. Inspired by modern engineering education platforms (specifically `designed-to-scale.vercel.app`), the visual style combines warm paper textures, isometric SVG diagrams, technical typography, and fluid responsive layouts.

## 2. Design Tokens & Theme Mapping
Defined in `frontend/src/index.css` via Tailwind CSS v4 `@theme`:
- **Paper Canvas (`--color-paper`):** `#f4ebe0`
- **Sidebar & Secondary Surfaces (`--color-paper-2`):** `#faf4ea`
- **Elevated Surfaces (`--color-surface`):** `#fffdf8`
- **Hairline Dividers (`--color-line`):** `#e6d9c6`
- **Strong Borders (`--color-line-strong`):** `#d4c3a8`
- **High-Contrast Text (`--color-ink`):** `#231c14`
- **Secondary Text (`--color-ink-2`):** `#5f5446`
- **Muted Hints (`--color-ink-3`):** `#8a7d6c`
- **Action Accent (`--color-accent`):** `#c4532d`
- **Action Hover (`--color-accent-600`):** `#a84322`
- **Action Tint (`--color-accent-50`):** `#fbece5`
- **Success (`--color-success`):** `#3f7d4e`
- **Info (`--color-info`):** `#2f6f8f`
- **Warning (`--color-warning`):** `#b7791f`
- **Danger (`--color-danger`):** `#b3392f`

## 3. UI Component Layer (`src/components/ui/`)
All pages consume standardized atomic primitives:
1. `Button`: Pill-shaped buttons (`primary`, `secondary`, `ghost`, `danger`) with 44px minimum tap targets.
2. `Card`: 16px radius cards with `--shadow-card` elevation and subtle 1px `--color-line` border.
3. `Input`, `Select`, `Textarea`, `Field`: 10px radius form controls with 16px mobile text and accent focus rings.
4. `Chip` & `Tabs`: Segmented controls with counter badges and keyboard access.
5. `Table`: Responsive table that transforms into labelled stacked cards on mobile screens (`< 768px`).
6. `PageHeader`: Breadcrumb-enabled title headers using Fraunces serif and action slots.
7. `EmptyState`: Isometric visual with friendly title, guidance message, and primary CTA.
8. `IsoDiagram`: Step-through animated SVG diagram engine with auto-advance and playback controls.

## 4. Responsive Layout Rules
- **Desktop ($\ge$ 1024px):** Fixed 280px left navigation, sticky top bar, centered reading width.
- **Tablet (640px – 1023px):** Off-canvas slide-over navigation drawer, 2-column KPI grids.
- **Mobile (< 640px):** Single column, 16px side padding, full-width viewBox diagrams, no horizontal page overflow.
