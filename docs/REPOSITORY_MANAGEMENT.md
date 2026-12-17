# LogiFlows Global Limited — Repository Management & Branch Synchronization

## 1. Canonical Branch Taxonomy

| Branch | Role | Promotion Rule |
|---|---|---|
| **`main`** | Stable verified production releases | Pull Request from reviewed release / integration branch only; never commit directly |
| **`phase-18.2/virudhunagar-platform-consolidation`** | Historical Virudhunagar prototype baseline (`671dc2a`) | Preserve immutable baseline history |
| **`phase-19/hybrid-cloud-firebase-integration`** | Primary Phase 19 active integration branch (Neon + Firebase + Render/Vercel readiness) | All features, bugfixes, schema migrations, and regression tests integrate here first |
| **`deploy/backend-render`** | Render Free backend deployment target (`render.yaml`, `rootDir: backend`) | Synchronized cleanly from verified `phase-19/hybrid-cloud-firebase-integration` commit SHA |
| **`deploy/frontend-vercel`** | Vercel Hobby frontend deployment target (`frontend/vercel.json`, root directory `frontend`) | Synchronized cleanly from matching verified `phase-19/hybrid-cloud-firebase-integration` commit SHA |

---

## 2. Synchronizing Integration & Deployment Branches

Prevent drift between backend (`deploy/backend-render`) and frontend (`deploy/frontend-vercel`) deployments:

```bash
# 1. Verify active integration branch passes secret scan, tests & builds
git switch phase-19/hybrid-cloud-firebase-integration
python backend/scripts/secret_scan.py

# 2. Promote verified SHA cleanly to both deployment branches
git switch deploy/backend-render
git merge --ff-only phase-19/hybrid-cloud-firebase-integration

git switch deploy/frontend-vercel
git merge --ff-only phase-19/hybrid-cloud-firebase-integration
```

---

## 3. Recovering Remote GitHub Visibility & Branch Protection

If `phase-19/hybrid-cloud-firebase-integration`, `deploy/backend-render`, or `deploy/frontend-vercel` exist locally but are not yet pushed to GitHub:

```bash
git push -u origin phase-19/hybrid-cloud-firebase-integration
git push -u origin deploy/backend-render
git push -u origin deploy/frontend-vercel

# Verify exact remote SHAs on GitHub
git ls-remote --heads origin phase-19/hybrid-cloud-firebase-integration deploy/backend-render deploy/frontend-vercel
```

### Recommended GitHub Branch Protection (Owner Settings -> Branches)
Configure on `main`, `phase-19/hybrid-cloud-firebase-integration`, `deploy/backend-render`, and `deploy/frontend-vercel`:
- Block force-pushes and branch deletion.
- Require CI checks (`ci.yml` / `backend-render-ci.yml` / `frontend-vercel-ci.yml`) before merge while keeping owner privileges intact for repository maintenance.
