# Branch Management Guide

## Branch policy

- `main`: stable releases only; do not commit directly.
- `phase-19/hybrid-cloud-firebase-integration`: Phase 19 cloud integration.
- `phase-20/virudhunagar-frontend-consolidation`: intended Phase 20 frontend consolidation branch.
- `deploy/backend-render`: controlled backend release promotion.
- `deploy/frontend-vercel`: controlled frontend release promotion.
- `feature/*`: isolated feature development.
- `fix/*`: bug fixes.
- `hotfix/*`: urgent production fixes.

## Repository configuration

This repository is configured for `push.default=simple` and `push.autoSetupRemote=true`.

## Publishing and upstreams

Use `git push -u origin <branch-name>` only after reviewing the branch and outgoing changes.
For an existing remote branch with compatible history, use:

```text
git branch --set-upstream-to=origin/<branch-name> <branch-name>
```

Do not use force-push or delete branches to resolve divergent history.

## Deployment promotion

Deployment branches must only receive reviewed, tested releases. Confirm automatic deployment settings and obtain approval before pushing to branches connected to Render or Vercel.

