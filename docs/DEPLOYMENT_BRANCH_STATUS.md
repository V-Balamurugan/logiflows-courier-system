# Deployment Branch Status

## Backend: `deploy/backend-render`

- Local SHA: `c486351`
- GitHub remote SHA: `5bc7596`
- The remote tip is an ancestor of the local branch; local is ahead by one commit.
- Upstream: `origin/deploy/backend-render`.
- Publication: not performed; obtain approval before pushing the local commit or promoting a release.
- Deployment status: unknown; Render dashboard not inspected.

## Frontend: `deploy/frontend-vercel`

- Local SHA: `c486351`.
- No corresponding GitHub branch was found.
- Upstream: none.
- Publication: not performed; creating/updating this deployment branch may trigger Vercel.
- Deployment status: unknown; Vercel dashboard not inspected.

## Required before promotion

- Run relevant backend tests and frontend checks/build.
- Review environment and API configuration.
- Verify Firebase compatibility and Virudhunagar-only scope.
- Confirm Render and Vercel automatic deployment settings.
- Obtain explicit approval for any push that may trigger deployment.

