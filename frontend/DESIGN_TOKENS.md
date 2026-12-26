# LogiFlows Design Tokens Specification
*Reverse-Engineered from [Designed to Scale](https://designed-to-scale.vercel.app/) & Master Prompt Specifications*

**Date:** November 27, 2026  
**Theme:** Warm Paper + Isometric Illustration (100% Light-Only)  
**Status:** Canonical Reference

---

## 1. Palette & Surfaces

| Token Name | Value | Provenance | Description |
| :--- | :--- | :--- | :--- |
| `--color-paper` | `#f4ebe0` | Live Reference (theme-color) | Master page background (warm cream canvas) |
| `--color-paper-2` | `#faf4ea` | Live Reference (`--paper-2` / Prompt) | Sidebar background, secondary table bands |
| `--color-surface` | `#fffdf8` | Master Prompt / Live Reference | Cards, modals, inputs, detail drawers |
| `--color-surface-subtle` | `#f7efe4` | Live Reference (`--sheet`) | Active tab backgrounds, subtle hover highlights |
| `--color-line` | `#e6d9c6` | Master Prompt / Live (`--line-soft`) | Hairline borders, dividers, table separators |
| `--color-line-strong`| `#d4c3a8` | Master Prompt / Live (`--line-strong`)| Active card borders, tactile shadows |
| `--color-ink` | `#231c14` | Master Prompt / Live (`--ink` #1d1b18)| Primary high-contrast typography |
| `--color-ink-2` | `#5f5446` | Master Prompt / Live (`--muted` #6f6961) | Secondary descriptive text, breadcrumbs |
| `--color-ink-3` | `#8a7d6c` | Master Prompt / Live (`--muted-2` #8b847a) | Placeholders, inactive icons, subtle hints |
| `--color-accent` | `#c4532d` | Master Prompt / Live (`--rust` #d0683a) | Primary action buttons, active links, pulses |
| `--color-accent-600`| `#a84322` | Master Prompt (`(assumed)`) | Button hover state, focus rings |
| `--color-accent-50` | `#fbece5` | Master Prompt (`(assumed)`) | Selected card fill, badge background |
| `--color-info` | `#2f6f8f` | Master Prompt / Live Reference | In-transit parcels, linehaul badges |
| `--color-info-50` | `#e6f1f6` | Master Prompt (`(assumed)`) | Info badge background |
| `--color-success` | `#3f7d4e` | Master Prompt / Live (`--green-3`)| Delivered status, verified custody |
| `--color-success-50`| `#e8f3ea` | Master Prompt (`(assumed)`) | Success badge background |
| `--color-warning` | `#b7791f` | Master Prompt / Live (`--c-e8a33a`)| Out-for-delivery, low confidence warnings |
| `--color-warning-50`| `#fbf1de` | Master Prompt (`(assumed)`) | Warning badge background |
| `--color-danger` | `#b3392f` | Master Prompt / Live (`--c-c0392b`)| Failed, cancelled, SLA breach alerts |
| `--color-danger-50` | `#fbe9e6` | Master Prompt (`(assumed)`) | Danger badge background |

---

## 2. Typography Hierarchy

- **Display & Headings:** `Fraunces`, `Georgia`, serif (optical sizing, weight 600)
  - `Display / Hero`: `clamp(2.25rem, 5vw + 1rem, 4rem)`, line-height `1.15`, letter-spacing `-0.02em`
  - `H1`: `clamp(1.875rem, 3.5vw + 1rem, 2.25rem)`, line-height `1.2`
  - `H2`: `clamp(1.375rem, 2vw + 1rem, 1.625rem)`, line-height `1.25`
  - `H3`: `1.125rem` (18px), line-height `1.35`
- **Body & UI:** `Inter`, system-ui, -apple-system, sans-serif
  - `Body`: `15px` - `16px` (1rem), line-height `1.65`
  - `Paragraph Max Width`: `70ch`
  - `Small / Captions`: `13px` (0.8125rem), line-height `1.5`
- **Technical & Codes:** `JetBrains Mono`, ui-monospace, monospace
  - `Tracking Numbers & Route Codes`: `13px` - `14px`, weight `600`, uppercase
  - `Timestamps & Metrics`: `12px` - `13px`

---

## 3. Radii, Shadows & Elevations

- **Radii:**
  - `Card / Panel`: `16px` (`--radius-card`)
  - `Control / Input / Select`: `10px` (`--radius-control`)
  - `Pills / Badges / Action Buttons`: `999px` (`--radius-pill`)
- **Shadow Recipes:**
  - `Card Shadow`: `0 1px 0 rgba(60, 40, 20, 0.04), 0 6px 20px -12px rgba(60, 40, 20, 0.18)`
  - `Pop Shadow / Modal`: `0 18px 50px -20px rgba(60, 40, 20, 0.35)`
  - `Tactile Subtle`: `0 1px 2px rgba(60, 40, 20, 0.06)`
- **Scrim / Backdrop Overlay:**
  - `Modal & Drawer Scrim`: `rgba(60, 40, 20, 0.28)` with `backdrop-filter: blur(2px)`

---

## 4. Components & Controls Specification

- **Buttons:**
  - `Primary`: Accent background (`--color-accent`), warm cream text (`--color-paper`), pill-shaped (`999px`), min height `44px`, hover lifts `1px` with card shadow.
  - `Secondary`: Transparent background, 1.5px ink border (`--color-ink`), min height `44px`.
  - `Ghost`: Transparent, ink-2 text, hover `bg-[var(--color-paper-2)]`.
  - `Danger`: Danger background (`--color-danger`), white/cream text.
- **Inputs & Fields:**
  - Background `--color-surface`, 1px border `--color-line`, 10px radius, 16px text on phones to prevent iOS auto-zoom, focus ring 2px `--color-accent` with 2px offset.
- **Badges:**
  - Pill-shaped (`rounded-full`), JetBrains Mono, uppercase small caps, 1px border, tinted background (50 tone).
- **Steppers & Diagrams:**
  - Isometric nodes with 1.5px `--color-ink` stroke, active node terracotta outline and pulse, 2px connecting lines with animated packet dots.
  - Under-diagram caption card with mono "Step X / Y" indicator.
  - Pill navigation buttons (`Prev`, `Play / Pause`, `Next`, `Reset`).

---

## 5. Responsive Breakpoint Rhythm

- **Mobile (< 640px):**
  - Single column, 16px side padding (`px-4`), bottom-sticky actions, touch targets $\ge 44\text{px}$, tables collapse to labelled stacked cards.
- **Tablet (640px – 1023px):**
  - Sidebar collapses to off-canvas slide-over drawer triggered by menu hamburger button.
  - 2-column KPI grids, responsive modal sheets.
- **Desktop ($\ge$ 1024px):**
  - Fixed 280px left sidebar, sticky header with breadcrumbs.
  - Main reading content constrained to `max-w-[760px]`, diagrams up to `max-w-[1100px]`.
