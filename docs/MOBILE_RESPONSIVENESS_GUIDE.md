# Mobile & Tablet Responsiveness Guide — LogiFlows Global Limited

## Target Breakpoints & Layouts
- **Mobile (`320px–639px`):** Single-column stacked layouts, `overflow-x-hidden` root guards, minimum `38–44px` tap targets (`btn-pill`, filter pills, action buttons), clean collapsible drawer sidebar.
- **Tablet (`640px–1023px`):** Two-column dense operational cards (`sm:grid-cols-2`), horizontal filter wrapping without clipped controls.
- **Desktop (`1024px–1440px+`):** Persistent collapsible sidebar + four-column KPI summaries + split workspace drawers & route maps.

## Weak-Network Field Driver Resilience (`frontend/src/utils/offlineQueue.ts`)
- `useNetworkResilience()` tracks `navigator.onLine`, surfaces clear online/offline connection pills on `DriverModePage`, and allows queueing **non-sensitive operational retries** (`POST` / `PATCH` / `PUT`) with deterministic `Idempotency-Key` headers (`lf-idem-req-...`).
- **Sensitive Security Exclusion:** `sanitizePayloadForQueue()` explicitly strips `otp_code`, `otp`, `password`, `signature_data`, `token`, and `secret` before `localStorage` persistence. Final OTP verification and signature confirmation are never auto-completed offline silently.
- Upon reconnect (`window.online`), `flushQueue()` replays queued idempotent actions sequentially, dropping permanent `4xx` server rejections cleanly rather than infinite retry loops.
