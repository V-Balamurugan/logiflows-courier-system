# Contributing to LogiFlows Global Limited

## 1. Branch Strategy
- **`main`**: Stable verified releases only. Never push direct feature commits to `main`.
- **`phase-18.2/virudhunagar-platform-consolidation`**: Historical Virudhunagar prototype baseline (do not rewrite history).
- **`phase-19/hybrid-cloud-firebase-integration`**: Active hybrid-cloud integration branch (Neon PostgreSQL + Firebase + Render/Vercel readiness). All feature, fix, and test work integrates here first.
- **`deploy/backend-render`**: Backend deployment branch pointing Render (`render.yaml`, `rootDir: backend`) at a verified Phase 19 release SHA.
- **`deploy/frontend-vercel`**: Frontend deployment branch pointing Vercel (`frontend/vercel.json`, root directory `frontend`) at the matching verified Phase 19 release SHA.
- Short-lived branches (`feature/*`, `fix/*`) must merge cleanly into `phase-19/hybrid-cloud-firebase-integration` before promoting to `deploy/*`.

## 2. Commit Standards (Conventional Commits)
- Format: `<type>(<scope>): <short imperative summary>` (e.g., `feat(auth): ...`, `fix(database): ...`, `docs(deployment): ...`, `ci(backend): ...`, `test(routes): ...`).
- Keep commits atomic, review staged diffs (`git diff --cached --check`), and never commit `.env*`, service account JSON, temporary `.db`/`.sqlite*` files, or build artifacts.

## 3. Protected Features & Data Governance
Respect existing consolidation decisions in [`docs/FEATURE_CONSOLIDATION_DECISIONS.md`](docs/FEATURE_CONSOLIDATION_DECISIONS.md) (`CONSOL-001`..`CONSOL-006`) and [`docs/DATA_CLEANUP_PLAN.md`](docs/DATA_CLEANUP_PLAN.md) (`DATA-001`..`DATA-002`). Do not delete protected features or reference datasets without explicit owner approval.

## 4. Mandatory Pre-PR Verification
- **Secrets:** `python backend/scripts/secret_scan.py` (`0 findings`)
- **Backend (Windows / Ubuntu):** `cd backend && ENVIRONMENT=test python -m pytest -q --cov=app --cov-fail-under=80`
- **Migrations:** `cd backend && python scripts/migrate.py --check-only`
- **Frontend:** `cd frontend && npm run lint && npx tsc -b && npm test && VITE_ENABLE_DEMO_CREDENTIALS=false VITE_ENABLE_DEMO_FEATURES=false npm run build`
