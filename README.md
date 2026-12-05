# Memories — Consent-Locked Multimodal Digital Legacy Vault

Built for **JustBuildLah with Gemini for Everyone (Singapore)** • Target Region: `asia-southeast1`

**Memories** preserves verified physical Singapore locations, authenticated heirloom photographs, acoustic voice identity, and authentic speaking style (idiolect, rhythm, and Singlish nuances) so future children or descendants can hold strictly grounded spoken conversations with their ancestor's vault.

---

## Quick Start (Zero-Config Local Development)

### 1. Backend (`FastAPI` on `:8000`)
```bash
cd backend
cp .env.example .env
# Optional: Add GEMINI_API_KEY, ELEVENLABS_API_KEY, GOOGLE_MAPS_API_KEY to .env
# Runs out-of-the-box with USE_LOCAL_STORE=true even before keys are attached!
uv venv .venv --python 3.11
uv pip install -r requirements.txt --python .venv
.venv/Scripts/uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (`Next.js` on `:3000`)
```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000` to explore **Mode A: Creator Studio** (`/creator`) and **Mode B: Descendant Vault** (`/vault`).

### 3. Run Acceptance Verification Matrix (`pytest`)
```bash
cd backend
.venv/Scripts/pytest -v
```
