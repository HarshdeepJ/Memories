param(
    [Parameter(Mandatory = $true)][string]$ProjectId,
    [Parameter(Mandatory = $true)][string]$GeminiApiKey,
    [string]$ElevenLabsApiKey = "",
    [string]$Region = "asia-southeast1"
)

$ErrorActionPreference = "Stop"
$BucketName = "memories-vault-sg-$ProjectId"
$RepoName = "memories-repo"

Write-Host "==> Deploying Memories to GCP Project: $ProjectId ($Region)"
gcloud config set project $ProjectId

Write-Host "==> 1/6 Enabling required Google Cloud APIs..."
gcloud services enable `
    run.googleapis.com `
    cloudbuild.googleapis.com `
    artifactregistry.googleapis.com `
    firestore.googleapis.com `
    storage.googleapis.com

Write-Host "==> 2/6 Ensuring Artifact Registry repository & GCS bucket..."
try { gcloud artifacts repositories describe $RepoName --location=$Region *> $null } catch {
    gcloud artifacts repositories create $RepoName --repository-format=docker --location=$Region
}
try { gcloud storage buckets describe "gs://$BucketName" *> $null } catch {
    gcloud storage buckets create "gs://$BucketName" --location=$Region --uniform-bucket-level-access
}

Write-Host "==> 3/6 Ensuring Cloud Firestore (Native Mode) & 768-dim Vector Index..."
try { gcloud firestore databases describe --database="(default)" *> $null } catch {
    gcloud firestore databases create --database="(default)" --location=$Region --type=firestore-native
}
try {
    gcloud firestore indexes composite create `
        --database="(default)" `
        --collection-group="memories" `
        --query-scope="COLLECTION" `
        --field-config='field-path=embedding_vector,vector-config={"dimension":"768","flat":"{}"}'
} catch {
    Write-Host "    (Vector index already exists or is building)"
}

Write-Host "==> 4/6 Building & deploying memories-backend..."
$BackendImage = "$Region-docker.pkg.dev/$ProjectId/$RepoName/memories-backend:latest"
gcloud builds submit ./backend --tag $BackendImage

$EnvVars = "GEMINI_API_KEY=$GeminiApiKey,ELEVENLABS_API_KEY=$ElevenLabsApiKey,GOOGLE_CLOUD_PROJECT=$ProjectId,GOOGLE_CLOUD_REGION=$Region,GCS_BUCKET_NAME=$BucketName,USE_LOCAL_STORE=false,ENABLE_CHIRP_CUSTOM_VOICE=false,GROUNDED_DISTANCE_THRESHOLD=0.36"
gcloud run deploy memories-backend `
    --image $BackendImage `
    --region $Region `
    --platform managed `
    --allow-unauthenticated `
    --memory 1Gi `
    --cpu 1 `
    --timeout 3600 `
    --session-affinity `
    --set-env-vars $EnvVars

$BackendUrl = (gcloud run services describe memories-backend --region $Region --format="value(status.url)").Trim()
Write-Host "    Backend live at: $BackendUrl"

Write-Host "==> 5/6 Updating BACKEND_PUBLIC_URL on memories-backend..."
gcloud run services update memories-backend --region $Region --update-env-vars "BACKEND_PUBLIC_URL=$BackendUrl"

Write-Host "==> 6/6 Building & deploying memories-frontend..."
$FrontendImage = "$Region-docker.pkg.dev/$ProjectId/$RepoName/memories-frontend:latest"
Copy-Item ./deploy/frontend_cloudbuild.yaml ./frontend/cloudbuild.tmp.yaml -Force
gcloud builds submit ./frontend `
    --config ./frontend/cloudbuild.tmp.yaml `
    --substitutions "_BACKEND_URL=$BackendUrl,_IMAGE_URI=$FrontendImage"
Remove-Item ./frontend/cloudbuild.tmp.yaml -Force

gcloud run deploy memories-frontend `
    --image $FrontendImage `
    --region $Region `
    --platform managed `
    --allow-unauthenticated `
    --memory 512Mi `
    --cpu 1

$FrontendUrl = (gcloud run services describe memories-frontend --region $Region --format="value(status.url)").Trim()
Write-Host ""
Write-Host "=================================================================="
Write-Host " DEPLOYMENT COMPLETE (Singapore — $Region)"
Write-Host " Frontend URL: $FrontendUrl"
Write-Host " Backend  URL: $BackendUrl"
Write-Host "=================================================================="
