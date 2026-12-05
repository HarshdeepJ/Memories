# Deploying Memories to Google Cloud Run (`asia-southeast1`)

This deploys:
- **`memories-backend`** (FastAPI + `ffmpeg` + Gemini Live WebSockets + SSE RAG) on Cloud Run (`--session-affinity --timeout=3600`)
- **`memories-frontend`** (Next.js) on Cloud Run wired automatically to your live backend URL
- **Cloud Firestore (Native Mode)** with a 768-dim vector index on `memories.embedding_vector`
- **Google Cloud Storage** bucket (`memories-vault-sg-<PROJECT_ID>`) in Singapore

---

## Option 1 — Fastest: Google Cloud Shell (No Local `gcloud` Needed)

1. Open [Google Cloud Console](https://console.cloud.google.com) and click the **Activate Cloud Shell** (`>_`) icon in the top-right.
2. Push this repo to GitHub (or zip & upload `Memories` via Cloud Shell's **⋮ → Upload** menu), then `cd` into the project root.
3. Run:
   ```bash
   export PROJECT_ID="your-gcp-project-id"
   export GEMINI_API_KEY="your-gemini-api-key"
   export ELEVENLABS_API_KEY="your-elevenlabs-api-key"
   bash deploy/deploy_cloud_run.sh
   ```
4. At the end, open the printed **Frontend URL** (`https://memories-frontend-....run.app`)! Because Cloud Run serves over HTTPS, browser microphone access (`getUserMedia`) works automatically.

---

## Option 2 — Local Windows PowerShell (If You Install `gcloud` CLI)

```powershell
gcloud auth login
.\deploy\deploy_cloud_run.ps1 `
  -ProjectId "your-gcp-project-id" `
  -GeminiApiKey "your-gemini-api-key" `
  -ElevenLabsApiKey "your-elevenlabs-api-key"
```
