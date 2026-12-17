#!/usr/bin/env bash
# LogiFlows Google Cloud Run + Cloud Scheduler Reference Deployment Script (Not Executed Automatically)
set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-asia-south1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-logiflows-backend}"
REPO_NAME="${ARTIFACT_REPO:-logiflows}"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}/${SERVICE_NAME}:latest"

echo "==> Building Cloud Run image ${IMAGE_URI}"
gcloud builds submit ./backend \
  --project="${PROJECT_ID}" \
  --tag="${IMAGE_URI}"

echo "==> Deploying ${SERVICE_NAME} to Google Cloud Run (scale-to-zero low-cost profile)"
gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --image="${IMAGE_URI}" \
  --platform=managed \
  --min-instances=0 \
  --max-instances=3 \
  --cpu=1 \
  --memory=512Mi \
  --concurrency=20 \
  --timeout=120 \
  --allow-unauthenticated \
  --set-env-vars="ENVIRONMENT=production,DEPLOYMENT_PROFILE=virudhunagar_prototype,ACTIVE_STATE=TN,ACTIVE_DISTRICTS=VIRUDHUNAGAR,ALLOW_INTER_DISTRICT_SHIPMENTS=false,LOGISTICS_WORKFLOW_MODE=manual,AUTH_PROVIDER=firebase,FIREBASE_ENABLED=true,FIREBASE_REALTIME_GPS_ENABLED=true,FIREBASE_PUSH_ENABLED=true,DB_POOL_MODE=serverless_nullpool,BACKGROUND_WORKER_MODE=cloud_scheduler,CLOUD_SCHEDULER_ALLOW_OIDC=true,UVICORN_WORKERS=1" \
  --set-secrets="DATABASE_URL=logiflows-neon-db-url:latest,SECRET_KEY=logiflows-jwt-secret:latest,WORKER_TRIGGER_SECRET=logiflows-worker-secret:latest,FIREBASE_CREDENTIALS_JSON=logiflows-firebase-sa:latest"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --project="${PROJECT_ID}" --region="${REGION}" --format='value(status.url)')"
echo "==> Cloud Run URL: ${SERVICE_URL}"
echo "==> Next: Configure Cloud Scheduler job targeting ${SERVICE_URL}/api/v1/system/worker/tick every 1 minute with X-Worker-Secret or OIDC token."
