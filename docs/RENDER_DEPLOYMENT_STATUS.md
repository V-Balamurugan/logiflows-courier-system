# Phase 19-R — Deployment Readiness & Status Tracker

| Classification Level | Meaning | Current Status |
|---|---|---|
| **`LOCAL VERIFIED`** | Startup memory (`150.46 MB` idle / `269.45 MB` peak ML), dynamic port Uvicorn (`9045`), live Neon Alembic (`6a7b8c9d0e1f`), external worker (`run_worker.py --once`), secret scan (`0 findings`), `246` pytest passing (`82.87%` coverage), & `render.yaml` verified locally. | **ACHIEVED** |
| **`DEPLOYMENT READY`** | Dedicated branch `deploy/backend-render`, `render.yaml`, `backend/.env.example`, `scripts/migrate.py`, `scripts/run_worker.py`, `GET /live` + `/ready`, and `.github/workflows/backend-render-ci.yml` committed and ready for GitHub push + Render import. | **ACHIEVED** |
| **`CLOUD DEPLOYED`** | Render Web Service provisioned from `deploy/backend-render` with secrets configured and RTDB security rules deployed via Firebase CLI. | **NOT STARTED (Awaiting Owner Approval & Account Auth)** |
| **`CLOUD VERIFIED`** | Public `https://<render-service>.onrender.com/live`, `/health`, `/ready`, and Vercel cross-origin API calls independently verified over HTTPS. | **PENDING CLOUD DEPLOYMENT** |

---

## Remaining Owner Actions Before Cloud Verification
1. Push branch `deploy/backend-render` to `origin` from an environment with trusted GitHub TLS certificates (`git ls-remote origin` hit sandbox `SEC_E_UNTRUSTED_ROOT` here).
2. Create the Render Free Web Service from [`render.yaml`](../render.yaml) on branch `deploy/backend-render`, populate secret environment variables & Render Secret File (`FIREBASE_CREDENTIALS_FILE`), and approve first manual deploy (`autoDeploy: false`).
3. Deploy Firebase RTDB rules (`firebase deploy --only database --project logflows-73798`) with Storage kept disabled (`FIREBASE_STORAGE_ENABLED=false`).
4. Configure Vercel frontend `VITE_API_BASE_URL=https://<actual-render-host>` (origin only, no `/api/v1` suffix) and test end-to-end Sivakasi→Rajapalayam parcel booking cleanly.
