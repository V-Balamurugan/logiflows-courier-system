# Phase 19-R — Render Free Resource & Concurrency Benchmark

> **Scope Note:** All measurements below were observed on the local Windows x64 (`Python 3.14.7`) host (`GetProcessMemoryInfo` `WorkingSetSize` / `PeakWorkingSetSize`, Uvicorn `--workers 1` on dynamic port `9045` connected to live Neon PostgreSQL `neondb`). Actual deployed Render Free Linux container RSS (`512 MB` cgroup) can differ slightly due to glibc/Python 3.12 shared-library layout and must be verified again after owner-approved Render deploy.

---

## 1. Startup Memory & Time Optimization (Before vs. After)

| Measurement Point | Before Optimization | After Lazy ML/OR-Tools | Render Free 512 MB Headroom |
|---|---|---|---|
| Base Python process | `15.46 MB` | `15.75 MB` | — |
| `from app.main import app` | `283.11 MB` (`6,125.0 ms` wall / `4,296.9 ms` CPU) | **`140.36 MB`** (**`2,875.4 ms`** wall / **`2,453.12 ms`** CPU) | `371.64 MB` remaining (**-50.4% RAM**, **-53.1% startup time**) |
| After `GET /health` | `318.21 MB` | **`150.46 MB`** (`150.57 MB` peak) | **`361.43 MB` headroom** (**-52.7% RAM**) |
| After 3-stop `LocalHaversineOptimizer` | — | **`150.47 MB`** (`0.23 ms`) | `361.53 MB` headroom |
| Peak when loading `app.ml.inference` | `318.21 MB`+ | **`269.45 MB`** peak | **`242.55 MB` headroom** |

---

## 2. Live Uvicorn Dynamic-Port (`$PORT=9045`) & Concurrency Stress Benchmark

Tested with `uvicorn app.main:app --host 127.0.0.1 --port 9045 --workers 1` (`BACKGROUND_WORKER_MODE=external`) against live Neon PostgreSQL:

| Workload | Result | Total Wall Time | Avg Latency | P95 Latency | Notes |
|---|---|---|---|---|---|
| **`10` concurrent `GET /live`** | **`10 / 10` HTTP 200** | **`240.7 ms`** | **`191.27 ms`** | **`188.83 ms`** | Zero-DB probe (recommended Render `healthCheckPath`) |
| **`20` concurrent `GET /health`** | **`20 / 20` HTTP 200** | **`5,828.1 ms`** | **`4,848.50 ms`** | **`5,742.96 ms`** | Includes live remote Neon US-East TLS round-trip queries |

- **Why `/live` Matters on Render Free:** Because Neon + network TLS adds ~4–5.7s under 20 concurrent DB probes, configuring `healthCheckPath: /live` guarantees sub-250ms Render liveness checks while `/ready` and `/health` provide full database + Alembic readiness inspection cleanly.
- **OR-Tools & Memory Guardrail:** `ROUTING_SOLVER_TIME_LIMIT_SECONDS=3.0`, `MAX_ORTOOLS_STOPS=150`, `--workers 1`, and lazy loading prevent eager memory spikes inside the `512 MB` container.
