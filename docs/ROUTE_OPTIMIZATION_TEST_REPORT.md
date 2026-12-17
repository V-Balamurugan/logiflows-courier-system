# Phase 15 Route Optimization Test & Benchmark Report

## Automated Test Results (Executed Against Current Final Code)

| Suite | Command | Result | Scope & Coverage |
| :--- | :--- | :--- | :--- |
| **Backend Pytest** | `.\venv\Scripts\python -m pytest --cov=app --cov-report=term-missing -q` | **PASSED** (`176 passed`, `8 warnings`, `120.46s`) | `TOTAL Coverage: 88%` (`15,732` statements, `1,960` missed); `test_phase15_rapido_journeys_and_routes.py` (`7/7` @ `100%` test cov) |
| **Alembic Schema Check** | `.\venv\Scripts\python -m alembic check` | **PASSED** | `No new upgrade operations detected.` (Head `9c3d4e5f6a8b`; verified `upgrade -> downgrade 9b2c3d4e5f7a -> upgrade -> check`) |
| **Frontend Vitest** | `npm --prefix frontend run test` | **PASSED** (`56 passed` across `11` test files, `17.25s`) | UI + components + Driver Mode + Routes Workbench + TN Logistics |
| **TypeScript + Build** | `npm --prefix frontend run build` | **PASSED** | `tsc -b && vite build` exited `0` (`2,223` modules transformed, `1.09s`) |
| **Oxlint** | `npm --prefix frontend run lint` | **PASSED** | `0 errors` (`79 warnings`, `89` files in `505ms`) |
| **Playwright E2E (Desktop Chrome)** | `npx playwright test --project="Desktop Chrome"` | **PASSED** (`21 passed`, `59.6s`) | Includes Journey 1–21 (Booking Pin, Rapido Driver, Dispatcher Pool) |
| **Playwright E2E (Mobile Chrome)** | `npx playwright test --project="Mobile Chrome"` | **PASSED** (`21 passed`, `1.1m`) | Verified `390x844` mobile layout & Driver Ops Desk |
| **Playwright E2E (Tablet)** | `npx playwright test --project="Tablet"` | **PASSED** (`21 passed`, `1.1m`) | Verified `768x1024` responsive tablet layout |
| **Python Dependency Audit** | `.\venv\Scripts\pip-audit.exe -r requirements.txt` | **PASSED** | `No known vulnerabilities found` |
| **NPM Dependency Audit** | `npm --prefix frontend audit --audit-level=high` | **PASSED** | `found 0 vulnerabilities` |

## Measured Workload Benchmarks (`benchmark-phase15`)
Executed via `.\venv\Scripts\python -m app.cli benchmark-phase15` (`run_phase15_workload_benchmarks`):

| Parcels | Elapsed Time (ms) | Avg Latency / Parcel (ms) | Throughput (routes/sec) |
| :--- | :--- | :--- | :--- |
| 10 | 0.03 ms | 0.0030 ms | 100,000.0 /s |
| 50 | 0.09 ms | 0.0018 ms | 500,000.0 /s |
| 100 | 0.17 ms | 0.0017 ms | 588,235.3 /s |
| 500 | 0.87 ms | 0.0017 ms | 574,712.6 /s |
| 1,000 | 1.77 ms | 0.0018 ms | 564,971.8 /s |
