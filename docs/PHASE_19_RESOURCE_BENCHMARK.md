# Phase 19 — Memory & CPU Startup Resource Benchmark (Render Free 512 MB Validation)

> **Measurement Methodology:** Measured directly on Windows x64 (`Python 3.14.7`) in isolated clean-process runs using `GetProcessMemoryInfo` (`WorkingSetSize` and `PeakWorkingSetSize` via Win32 `psapi`) and `time.perf_counter()` / `time.process_time()`. Render Free runs Linux x86_64/Python 3.12 with cgroup memory limits (`512 MiB`); exact Linux RSS can differ slightly from Windows WorkingSet64 (~5–15% variation depending on shared libraries and jemalloc/glibc behavior).

---

## 1. Optimization Root Cause & Fixes Applied

Profiling cold import time with Python `-X importtime` revealed that [`backend/app/routers/ml.py`](../backend/app/routers/ml.py), [`backend/app/ml/registry.py`](../backend/app/ml/registry.py), [`backend/app/routers/reliability.py`](../backend/app/routers/reliability.py), and [`backend/app/services/routing/ortools_optimizer.py`](../backend/app/services/routing/ortools_optimizer.py) eagerly imported `scikit-learn` (`1302.3 ms`), `pandas` (`603.7 ms`), `numpy` (`115.0 ms`), `narwhals` (`71.7 ms`), `joblib` (`62.1 ms`), and `ortools` during FastAPI app startup — even when handling `/health` or core manual CRUD/booking traffic.

Applied optimizations:
1. Deferred `app.ml.data_extraction`, `inference`, `monitoring`, `recommendations`, `registry`, `training`, and `worker` imports inside route handlers in `backend/app/routers/ml.py` and `reliability.py`.
2. Deferred `import joblib` inside `save_verified_artifact` / `load_verified_artifact` in `backend/app/ml/registry.py`.
3. Added `_load_ortools()` lazy importer + `ROUTING_SOLVER_TIME_LIMIT_SECONDS` bound (default `3.0s`) inside `backend/app/services/routing/ortools_optimizer.py`.
4. Configured single Uvicorn worker (`--workers 1`) in [`render.yaml`](../render.yaml) & [`backend/Dockerfile`](../backend/Dockerfile).

---

## 2. Before vs. After Benchmark Results

| Metric | Before Lazy-Loading | After Lazy-Loading | Savings / Delta | Render Free Headroom (512 MB Cap) |
|---|---|---|---|---|
| **Base Python Process WS** | `15.46 MB` | `15.75 MB` | — | — |
| **`from app.main import app` Wall Time** | `6,125.00 ms` | **`2,875.40 ms`** | **`-3,249.60 ms (-53.1%)`** | Faster cold wake from 15m sleep |
| **`from app.main import app` CPU Time** | `4,296.90 ms` | **`2,453.12 ms`** | **`-1,843.78 ms (-42.9%)`** | Lower startup CPU burst |
| **Memory After `app` Import (WS)** | `283.11 MB` | **`140.36 MB`** | **`-142.75 MB (-50.4%)`** | `371.64 MB` remaining |
| **Memory After `GET /health` (WS / Peak)** | `318.21 MB` | **`150.46 MB` (`150.57 MB` peak)** | **`-167.75 MB (-52.7%)`** | **`361.43 MB` headroom** |
| **`LocalHaversineOptimizer` 3-Stop Route** | N/A | **`0.23 ms`** / **`150.47 MB`** | Zero heavy ML bloat | `361.53 MB` remaining |
| **Peak After On-Demand `app.ml.inference` Import** | `318.21 MB`+ | **`269.45 MB`** peak | Loads `sklearn`/`pandas` only if ML route called | **`242.55 MB` headroom** |

---

## 3. Startup Import Verification Flags
- `sklearn` loaded on startup: **`False`**
- `pandas` loaded on startup: **`False`**
- `numpy` loaded on startup: **`False`**
- `joblib` loaded on startup: **`False`**
- `ortools` loaded on startup: **`False`**

## 4. Solver & Resource Trade-Offs
- If batch `MLWorker` training runs concurrently with high-cardinality multi-vehicle OR-Tools optimization on large datasets inside a 512 MB Render Free container, memory spikes could approach the cgroup ceiling. For that reason, `render.yaml` sets `ML_TRAINING_ENABLED=false` and `BACKGROUND_WORKER_MODE=external_worker` on the Render Free web tier while running heavy training & continuous dispatch on the external Ubuntu host or Oracle Cloud Always Free (`deploy/oracle/docker-compose.oracle.yml`).
