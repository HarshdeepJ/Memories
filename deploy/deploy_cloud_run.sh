#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# Memories — One-Command Google Cloud Run Deployment (asia-southeast1, Singapore)
# Run directly in Google Cloud Shell (or any terminal with gcloud authenticated):
#   export PROJECT_ID="your-gcp-project-id"
#   export GEMINI_API_KEY="your-gemini-api-key"
#   export ELEVENLABS_API_KEY="your-elevenlabs-api-key" # optional
#   bash deploy/deploy_cloud_run.sh
# ==============================================================================

REGION="${REGION:-asia-southeast1}"
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
GEMINI_API_KEY="${GEMINI_API_KEY:-}"
ELEVENLABS_API_KEY="${ELEVENLABS_API_KEY:-}"

if [[ -z "$PROJECT_ID" ]]; then
  echo "ERROR: Set PROJECT_ID first (e.g., export PROJECT_ID=my-gcp-project)."
  exit 1
fi

if [[ -z "$GEMINI_API_KEY" ]]; then
  echo "ERROR: Set GEMINI_API_KEY first (e.g., export GEMINI_API_KEY=...)."
  exit 1
fi

BUCKET_NAME="memories-vault-sg-${PROJECT_ID}"
REPO_NAME="memories-repo"

echo "==> Deploying Memories to GCP Project: ${PROJECT_ID} (${REGION})"
gcloud config set project "${PROJECT_ID}"

echo "==> 1/6 Enabling required Google Cloud APIs..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  firestore.googleapis.com \
  storage.googleapis.com

echo "==> 2/6 Ensuring Artifact Registry repository & GCS bucket..."
gcloud artifacts repositories describe "${REPO_NAME}" --location="${REGION}" >/dev/null 2>&1 || \
  gcloud artifacts repositories create "${REPO_NAME}" \
    --repository-format=docker \
    --location="${REGION}"

gcloud storage buckets describe "gs://${BUCKET_NAME}" >/dev/null 2>&1 || \
  gcloud storage buckets create "gs://${BUCKET_NAME}" --location="${REGION}" --uniform-bucket-level-access

echo "==> 3/6 Ensuring Cloud Firestore (Native Mode) & 768-dim Vector Index..."
gcloud firestore databases describe --database="(default)" >/dev/null 2>&1 || \
  gcloud firestore databases create --database="(default)" --location="${REGION}" --type=firestore-native

gcloud firestore indexes composite create \
  --database="(default)" \
  --collection-group="memories" \
  --query-scope="COLLECTION" \
  --field-config="field-path=embedding_vector,vector-config={\"dimension\":\"768\",\"flat\":\"{}\"}" \
  2>/dev/null || echo "    (Vector index already exists or is building)"

echo "==> 4/6 Building & deploying memories-backend to Cloud Run..."
BACKEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}/memories-backend:latest"
gcloud builds submit ./backend --tag "${BACKEND_IMAGE}"

gcloud run deploy memories-backend \
  --image "${BACKEND_IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --timeout 3600 \
  --session-affinity \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY},ELEVENLABS_API_KEY=${ELEVENLABS_API_KEY},GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_REGION=${REGION},GCS_BUCKET_NAME=${BUCKET_NAME},USE_LOCAL_STORE=false,ENABLE_CHIRP_CUSTOM_VOICE=false,GROUNDED_DISTANCE_THRESHOLD=0.36"

BACKEND_URL="$(gcloud run services describe memories-backend --region "${REGION}" --format='value(status.url)')"
echo "    Backend live at: ${BACKEND_URL}"

echo "==> 5/6 Updating BACKEND_PUBLIC_URL on memories-backend..."
gcloud run services update memories-backend \
  --region "${REGION}" \
  --update-env-vars "BACKEND_PUBLIC_URL=${BACKEND_URL}"

echo "==> 6/6 Building & deploying memories-frontend to Cloud Run..."
FRONTEND_IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}/memories-frontend:latest"
cp ./deploy/frontend_cloudbuild.yaml ./frontend/cloudbuild.tmp.yaml
gcloud builds submit ./frontend \
  --config ./frontend/cloudbuild.tmp.yaml \
  --substitutions "_BACKEND_URL=${BACKEND_URL},_IMAGE_URI=${FRONTEND_IMAGE}"
rm -f ./frontend/cloudbuild.tmp.yaml

gcloud run deploy memories-frontend \
  --image "${FRONTEND_IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --memory 512Mi \
  --cpu 1

FRONTEND_URL="$(gcloud run services describe memories-frontend --region "${REGION}" --format='value(status.url)')"
echo ""
echo "=================================================================="
echo " DEPLOYMENT COMPLETE (Singapore — ${REGION})"
echo " Frontend URL: ${FRONTEND_URL}"
echo " Backend  URL: ${BACKEND_URL}"
echo "=================================================================="
