# LogiFlows Design System: Technical Specification

## 1. Overview & Vision
The LogiFlows Design System provides a cohesive, editorial, and technical user experience for mission-critical courier and freight operations. Inspired by technical publications, architectural schematics, and the interactive clarity of `designed-to-scale.vercel.app`, the system emphasizes:
- Tactile "paper and ink" surfaces.
- Precision 1px borders and structured hairline dividers.
- High-contrast technical monospace typography for tracking identifiers, timestamps, and metrics.
- Purposeful, restrained motion that clarifies system state without distracting dispatchers.

---

## 2. Design Tokens & CSS Variables

### 2.1 Color Tokens
The design system defines two authoritative color palettes: **Light (Paper)** and **Dark (Charcoal)**.

```css
:root {
  /* Canvas & Surfaces */
  --bg-canvas: #F4EFE7;
  --bg-surface: #FBF8F2;
  --bg-surface-elevated: #FFFFFF;
  --bg-surface-subtle: #EAE2D6;

  /* Inks & Text */
  --text-primary: #25231F;
  --text-secondary: #777168;
  --text-tertiary: #A29B90;
  --text-inverse: #FBF8F2;

  /* Borders & Dividers */
  --border-subtle: #E6DDD0;
  --border-default: #DDD3C5;
  --border-strong: #C6BBAC;

  /* Brand Accents */
  --accent-primary: #B76E43;       /* Warm Terracotta Rust */
  --accent-primary-hover: #9E5B33;
  --accent-secondary: #687C6B;     /* Sage Forest */
  
  /* Status & Operational States */
  --status-info: #6686A3;          /* Slate Cyan / In-Transit */
  --status-success: #558A59;       /* Olive Emerald / Delivered */
  --status-warning: #C18A36;       /* Warm Ochre / Pending */
  --status-danger: #B65349;        /* Terracotta Crimson / Failed */

  /* Shadows */
  --shadow-editorial: 1.5px 2.5px 0 var(--border-strong);
  --shadow-subtle: 0 1px 3px rgba(37, 35, 31, 0.04), 0 1px 2px rgba(37, 35, 31, 0.02);
  --shadow-elevated: 0 10px 25px -5px rgba(37, 35, 31, 0.08), 0 8px 10px -6px rgba(37, 35, 31, 0.04);
}

[data-theme="dark"] {
  /* Canvas & Surfaces */
  --bg-canvas: #191A18;
  --bg-surface: #232521;
  --bg-surface-elevated: #2D302A;
  --bg-surface-subtle: #20221E;

  /* Inks & Text */
  --text-primary: #EFE6D6;
  --text-secondary: #A3998B;
  --text-tertiary: #71685C;
  --text-inverse: #191A18;

  /* Borders & Dividers */
  --border-subtle: #29251F;
  --border-default: #342F28;
  --border-strong: #4F473D;

  /* Brand Accents */
  --accent-primary: #D07A4F;
  --accent-primary-hover: #E08B60;
  --accent-secondary: #7F9E83;

  /* Status & Operational States */
  --status-info: #7899B8;
  --status-success: #6CA570;
  --status-warning: #D49D4A;
  --status-danger: #C9665B;

  /* Shadows */
  --shadow-editorial: 1.5px 2.5px 0 #0D0E0C;
  --shadow-subtle: 0 1px 3px rgba(0, 0, 0, 0.2);
  --shadow-elevated: 0 10px 25px -5px rgba(0, 0, 0, 0.3);
}
```

### 2.2 Typography Hierarchy
- **Font Sans**: `'Inter', system-ui, -apple-system, sans-serif`
  Used for interface labels, form inputs, headlines, and narrative copy.
- **Font Mono**: `'JetBrains Mono', ui-monospace, Menlo, Monaco, Consolas, monospace`
  Used for tracking numbers, timestamps, route codes, coordinates, and metrics.

| Token | Size | Line Height | Weight | Usage |
| :--- | :--- | :--- | :--- | :--- |
| `text-display` | 24px (1.5rem) | 1.2 | 700 | Primary Page Titles, Major KPI Totals |
| `text-title` | 18px (1.125rem) | 1.3 | 600 | Section Headers, Drawer Titles |
| `text-body` | 14px (0.875rem) | 1.45 | 400 / 500 | Table Rows, Card Descriptions |
| `text-caption` | 12px (0.75rem) | 1.4 | 500 | Metadata, Subtitles, Badges |
| `text-micro` | 10px (0.625rem) | 1.3 | 600 (Mono) | Sequence Badges, Status Pills, Time Tags |

---

## 3. Component Architecture (`frontend/src/design-system/`)

```
frontend/src/design-system/
├── tokens/
│   └── index.ts                 # CSS variable helpers and color map
├── layouts/
│   ├── AppShell.tsx             # Master grid, responsive layout container
│   ├── PageHeader.tsx           # Contextual title, breadcrumbs, and action slot
│   └── DetailDrawer.tsx         # Slide-over operational inspection panel
├── components/
│   ├── MetricCard.tsx           # Editorial KPI card with trend & technical mono value
│   ├── StatusBadge.tsx          # Accessible, color-safe operational badges
│   ├── DataTable.tsx            # Styled data grid with hover and sortable headers
│   ├── FilterToolbar.tsx        # Search, status pills, and date filtering
│   ├── EmptyState.tsx           # Graphic empty state with clear call-to-action
│   └── TabNav.tsx               # Hairline segmented tab switcher
├── diagrams/
│   ├── LogisticsFlow.tsx        # Animated step-by-step parcel lifecycle
│   ├── BranchNetworkCanvas.tsx  # Interactive hub-and-spoke node canvas
│   ├── FlowNode.tsx             # Reusable interactive diagram node
│   └── AnimatedConnection.tsx   # SVG connector with flowing dashed particles
└── theme/
    └── ThemeToggle.tsx          # Day/Night switch button
```

---

## 4. Animation Principles

1. **Restraint & Purpose**: Every animation must convey an operational transition (e.g. parcel state advancement, route recalculation, drawer disclosure).
2. **Timing Functions**:
   - Micro-interactions (hover, button click): `150ms cubic-bezier(0.16, 1, 0.3, 1)`.
   - Layout transitions (drawer open, card expansion): `250ms cubic-bezier(0.16, 1, 0.3, 1)`.
   - Continuous flow indicators (SVG dashes): `1.8s linear infinite`.
3. **Reduced Motion**:
   All CSS animations query `@media (prefers-reduced-motion: reduce)` to disable pulse, rotation, and particle flows.

---

## 5. Accessibility (WCAG 2.1 AA)

- **Contrast**: All text tokens maintain $\ge 4.5:1$ contrast against their assigned surface.
- **Color Independence**: Status badges never rely on color alone; every badge includes semantic text and an accompanying icon (e.g., checkmark for Delivered, alert triangle for Exception).
- **Keyboard Navigation**: All interactive diagram nodes and table rows are focusable with `tabIndex={0}` and activate on `Enter` or `Space`.
- **Visible Focus Rings**: High-contrast 2px outline: `outline: 2px solid var(--accent-primary); outline-offset: 2px;`.

---

## 6. Phase 18.2 Brand Token Consolidation (`frontend/src/styles/tokens.css` & `frontend/src/index.css`)

- **Official Palette:** Midnight Black (`#030407`), Electric Cobalt Blue (`#1558C9` / `#1044A3`), and Acid Lime (`#D4FF24`) are standardized across `--lf-brand-*` and Tailwind v4 `@theme` variables (`--color-accent`, `--color-ink`, `--color-brand-black`, `--color-brand-lime`).
- **Domain Layouts Updated:**
  - `LandingPage.tsx`: Bilingual EN/TA hero, 6-step overview, 11 Virudhunagar town chips, serviceability checker, demonstration partner showcase, and customer FAQ accordion without unverified statistics.
  - `BookParcelPage.tsx`: 6-step guided progress bar (`Service Area -> Sender Details -> Receiver Details -> Parcel Specs -> Courier & Quote -> Payment & Confirm`) with Virudhunagar default corridor (`Sivakasi -> Sattur`).
  - `PublicTrackingPage.tsx`: Brand Cobalt UI, Virudhunagar tracking sample hint (`LF-VNR-1001`), SSE live milestone stream, and 9-stage customer progress bar.
  - `Footer.tsx`: Accurate Virudhunagar service status, removed unverified compliance claims, and consistent support contact address (`support@logiflows.example`).
