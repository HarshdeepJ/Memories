# Memories

https://memories-frontend-2ibcrhvcca-as.a.run.app/

### *Because one day, a photograph won't be enough — you will want to hear their voice again.*

> **Built for JustBuildLah with Gemini for Everyone (Singapore)** • Target Region: `asia-southeast1`  
> **The most human, technically uncompromising product built at the hackathon:** a consent-locked, zero-hallucination multimodal digital legacy vault that preserves not just *what* someone lived through, but **their real voice, their places, and the exact way they spoke to you.**

---

## Why Memories Exists

Every family has a quiet tragedy waiting in the future: the moment you realize you can no longer remember the exact cadence of your father's laugh, the warmth in your mother's voice when she tells you not to worry, or the story behind a faded photo on a Singapore evening.

Generic AI chatbots try to "imitate" loved ones by making things up. **That isn't legacy — that's fiction.** When someone you love is gone, an AI inventing fake memories breaks trust forever.

**Memories was built on a sacred promise:**
- **Never fabricate a memory.** If it wasn't lived and recorded, the vault refuses to guess.
- **Never clone a voice without living, spoken consent.** Every voice identity is cryptographically sealed to dual audio proof and speaker verification.
- **Keep the right words for the right day.** Some stories are for today; others wait silently inside milestone capsules until a child turns 21, walks down the aisle, or whispers that they feel lost.

This isn't just a hackathon project. It is a bridge across generations — engineered so that decades from now, a child can open a vault, hear their parent's real voice breathe through the speakers, see the sunlit photo of where it happened, and feel held by a story that is **100% real**.

---

## Experience the Story: *Wei Ming & Chloe*

Out of the box, **Memories** includes a rich Singapore demo vault (`sg_legacy_demo`) from **Dad (Wei Ming)** to his daughter **Chloe**, anchored across five iconic places:

| Place | Memory | Capsule Rule |
| :--- | :--- | :--- |
| **Marina Barrage** | *23rd Birthday Flypast* | Open — ready whenever Chloe asks |
| **Lau Pa Sat** | *Midnight Satay Supper* | Open — stories, companions, and everyday wisdom |
| **East Coast Park** | *Sunrise Cycling* | **Age-Gated (`HARD_AGE: 21+`)** — stays sealed if Chloe is under 21 |
| **Botanic Gardens Bandstand** | *Wedding Day Advice* | **Ceremonial Lock (`HARD_MANUAL`)** — hidden from LLM context until explicitly unlocked |
| **Henderson Waves** | *Rainy Evening Encouragement* | **Emotional Lock (`SOFT_INTENT: feeling_lost`)** — surfaces only when Chloe genuinely needs comfort |

Ask about a memory that happened, and the vault speaks in Wei Ming's cadence while surfacing the grounded photo and location. Ask about something never recorded (like an unlived trip to Tokyo), and the vault triggers a deterministic **`BOUNDARY_PIVOT`** instead of hallucinating. Ask about a sealed capsule, and it returns a gentle **`LOCKED_TEASER`** — **without the secret transcript or media ever entering the model's context window.**

---

## See It in Action

Stills from the demo video. The people are simulated, but every answer and photo comes from the running app.

**Wei Ming records a memory for Chloe.** He talks; the story, the place, and the day land in the Creator.

![Wei Ming dictating a memory in the Creator](docs/screenshots/01-creator-dictating.jpg)

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/02-grounded-marina-barrage.jpg" alt="Grounded recall of the Marina Barrage birthday memory" />
      <p><strong>Real memory.</strong> Chloe asks about his birthday at Marina Barrage. The photo surfaces and he tells the story he actually recorded.</p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/03-boundary-pivot-tokyo.jpg" alt="Boundary pivot when asked about a Tokyo trip that never happened" />
      <p><strong>No made-up memories.</strong> A Tokyo trip was never recorded, so the vault says so (<code>BOUNDARY_PIVOT</code>) and offers the nearest real memory.</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/04-locked-wedding-capsule.jpg" alt="Locked teaser for the wedding-day capsule" />
      <p><strong>Sealed capsule.</strong> The wedding-day message stays locked (<code>LOCKED_TEASER</code>). Its contents never reach the model until it is opened.</p>
    </td>
    <td width="50%">
      <img src="docs/screenshots/05-comfort-henderson-waves.jpg" alt="Comfort capsule at Henderson Waves unlocked by feeling lost" />
      <p><strong>Comfort when it is needed.</strong> "I'm feeling lost" unlocks the Henderson Waves story (<code>SOFT_INTENT: feeling_lost</code>).</p>
    </td>
  </tr>
</table>

The full video can be re-recorded from the running app with [`demo-video/build.sh`](demo-video/README.md).

---

## What Makes This the Best Product Built in the Hackathon

Most hackathon demos stop at a single prompt and a pretty UI. **Memories** solves the hardest problems in multimodal AI, voice ethics, latency, and factual safety — end to end:

### 1. Zero-Hallucination Determinism
Factuality is enforced in Python *before* and *after* LLM generation (`gatekeeper.py` & `rag_engine.py`):
- Indexed `MemoryNode` records combine **Place** (EXIF GPS + Singapore-biased Google Places resolution), **Moment** (photo/video keyframes, date, companions), and **Mindset** (reflections & core values).
- Vector retrieval via `gemini-embedding-001` (`768` dims) runs through strict distance thresholds (`GROUNDED_DISTANCE_THRESHOLD`, `LOCKED_TEASER_DISTANCE_THRESHOLD`).
- Unmatched queries deterministically fire `BOUNDARY_PIVOT`; locked milestone capsules stay strictly isolated from the LLM prompt until their age, manual, or emotional unlock condition is met.

### 2. Multimodal Vocal Consent Gate
Voice identity isn't stolen from a random clip. Enrollment requires **two 24 kHz, 16-bit mono LINEAR16 PCM WAV recordings** (`source_audio` + `consent_audio`):
- Transcoded and SHA-256 hashed via `ffmpeg` (`audio_processor.py`).
- **Gemini 2.5 Flash** natively verifies both **acoustic speaker match** and **verbatim consent script recitation** before unlocking voice synthesis (`CONSENT_LOCKED`).

### 3. Two-Layer Persona Replication (Voice + Idiolect)
Preserving someone means capturing both *how they sound* and *how they talk*:
- **Acoustic Voice Chain (`VoiceOrchestrator`):** Supports **Google Cloud Chirp 3 Instant Custom Voice** (with SynthID watermarking), automatic **ElevenLabs Instant Voice Cloning** circuit-breaker fallback (`eleven_flash_v2_5`), and **Gemini Preview TTS** (`gemini-2.5-flash-preview-tts`) + offline PCM fallback.
- **Linguistic Idiolect Extraction:** Builds a progressive `SpeakingStyleFingerprint` capturing natural phrasing, pauses, rhythm, and Singaporean English / Singlish warmth.

### 4. Real-Time Gemini Live Interviews + Sub-Second SSE Streaming
- **Mode A — Creator Studio (`/creator`):** Talk naturally with **Gemini Live** (`gemini-2.5-flash-native-audio-preview-12-2025`) over bidirectional WebSockets (`/api/v1/vaults/{vault_id}/live/creator`), or use Quick Direct Add to drop photos/videos, record reflections, and seal milestone capsules.
- **Mode B — Descendant Vault (`/vault`):** Converse live over WebSockets (`/live/vault`) or stream grounded answers via **Bifurcated SSE** (`/chat/stream`), which decouples fast visual/spatial `ui_sync` events from sentence-chunked gapless `audio_chunk` playback (`GaplessAudioQueue`).

### 5. Zero-Config Local Mode + Production Google Cloud Stack
- **Runs in 60 seconds with zero cloud setup:** `USE_LOCAL_STORE=true` activates a local JSON + NumPy cosine-similarity vector repository and static media server — it works even before API keys are added.
- **Cloud-Native Scale:** Built for **Google Cloud Run** (`asia-southeast1`), **Cloud Firestore (Native Mode Vector Search)**, and **Google Cloud Storage** V4 Signed URLs.

---

## Architecture & Repository Layout

```text
Memories/
├── docker-compose.yml                # One-command full-stack local container setup
├── PRD.md                            # Full product & engineering specification
├── backend/
│   ├── Dockerfile                    # python:3.11-slim + ffmpeg
│   ├── requirements.txt              # FastAPI, google-genai, Firestore, GCS, NumPy, Pillow
│   ├── .env.example
│   ├── tests/
│   │   └── test_acceptance_matrix.py # End-to-end deterministic & gatekeeping verification
│   └── app/
│       ├── main.py                   # FastAPI entrypoint, CORS, /health, static media mount
│       ├── config.py                 # Pydantic settings, Gemini models & distance thresholds
│       ├── api/
│       │   ├── routes_vault.py       # Vault CRUD, voice consent enrollment, capsule unlock, /demo/seed
│       │   ├── routes_ingest.py      # Multimodal photo/video + audio memory ingestion
│       │   ├── routes_chat.py        # Bifurcated SSE grounded conversation stream
│       │   └── routes_live.py        # Bidirectional Gemini Live WebSockets (Creator & Vault)
│       ├── schemas/                  # Pydantic contracts (Vault, MemoryNode, Voice, Ingestion, SSE)
│       └── services/
│           ├── audio_processor.py    # 24 kHz 16-bit mono PCM WAV transcoding + SHA-256
│           ├── media_processor.py    # Photo & video keyframe extraction
│           ├── voice_adapter.py      # Consent gate + Chirp 3 / ElevenLabs / Gemini TTS fallback
│           ├── spatial_service.py    # EXIF GPS + Singapore-biased Google Places resolution
│           ├── storage_service.py    # GCS V4 Signed URLs + local static media fallback
│           ├── repository.py         # Firestore Vector Search + Local JSON/NumPy store
│           ├── gatekeeper.py         # Age gating, soft-intent detection, locked isolation
│           ├── rag_engine.py         # Deterministic grounding state machine + sentence chunker
│           └── demo_seeder.py        # Seeds `sg_legacy_demo` (Dad Wei Ming -> Chloe)
├── frontend/
│   ├── Dockerfile
│   ├── package.json                  # Next.js 15, React 19, Tailwind CSS, Leaflet, Lucide
│   └── src/
│       ├── app/
│       │   ├── page.tsx              # Mode selector: Creator Studio vs. Descendant Vault
│       │   ├── creator/page.tsx      # Mode A: Voice consent, quick add & Live studio
│       │   └── vault/page.tsx        # Mode B: Grounded memories, spatial stage & voice orb
│       ├── components/               # LiveCreatorStudio, VoiceEnrollmentWizard, SpatialMapStage,
│       │                             # ArtifactPolaroid, TimeCapsuleDrawer, WaveformVoiceOrb
│       └── lib/                      # liveCreatorClient, liveVaultClient, sseClient, audioQueue, wavEncoder
├── demo-video/                   # Scripted demo video recorder (Playwright + ffmpeg)
├── docs/screenshots/             # README stills from the demo video
└── deploy/
    ├── CLOUD_RUN_DEPLOY.md           # Step-by-step Cloud Shell & PowerShell deployment guide
    ├── deploy_cloud_run.sh           # Automated Cloud Run + Firestore + GCS deployment (bash)
    ├── deploy_cloud_run.ps1          # Automated deployment (PowerShell)
    └── frontend_cloudbuild.yaml      # Next.js Cloud Build config
```

---

## Quick Start (Zero-Config Local Development)

### 1. Backend (`FastAPI` on `:8000`)
```bash
cd backend
cp .env.example .env
# Optional: Add GEMINI_API_KEY, ELEVENLABS_API_KEY, GOOGLE_MAPS_API_KEY to .env
# Works out of the box with USE_LOCAL_STORE=true even before keys are attached!
uv venv .venv --python 3.11
uv pip install -r requirements.txt --python .venv
.venv/Scripts/uvicorn app.main:app --reload --port 8000
```
*(On macOS/Linux, run `.venv/bin/uvicorn app.main:app --reload --port 8000`.)*

### 2. Frontend (`Next.js` on `:3000`)
```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

Open **`http://localhost:3000`** to step into:
- **Mode A — Creator Studio (`/creator`):** Enroll your consent-locked voice, talk through your life with Gemini Live, or upload photos/videos and seal milestone capsules.
- **Mode B — Descendant Vault (`/vault`):** Speak with the preserved vault, watch memories and places surface in real time, and experience time-locked capsules firsthand.

### Or Run with Docker Compose
```bash
docker compose up --build
```

---

## Acceptance Verification (`pytest`)

Every core safety, grounding, consent, and capsule invariant is verified by the automated acceptance suite in [`backend/tests/test_acceptance_matrix.py`](backend/tests/test_acceptance_matrix.py):

```bash
cd backend
.venv/Scripts/pytest -v
```

Test scenarios covered:
1. **Exact Grounded Recall** — Retrieves verified memories with provenance and spatial coordinates.
2. **Anti-Hallucination Boundary Pivot** — Refuses to invent unrecorded events (`BOUNDARY_PIVOT`).
3. **Emotional Soft-Intent Unlock** — Unlocks comfort capsules only on genuine emotional need (`feeling_lost`).
4. **Hard-Locked Capsule Protection & Ceremonial Unlock** — Isolates sealed capsules until explicitly unlocked.
5. **Age-Slider Gatekeeping, Voice Consent & Multimodal Ingest** — Enforces age thresholds and vocal consent verification end to end.

---

## Deploy to Google Cloud Run (`asia-southeast1`)

Full instructions are in [`deploy/CLOUD_RUN_DEPLOY.md`](deploy/CLOUD_RUN_DEPLOY.md). In Google Cloud Shell:

```bash
export PROJECT_ID="your-gcp-project-id"
export GEMINI_API_KEY="your-gemini-api-key"
export ELEVENLABS_API_KEY="your-elevenlabs-api-key"
bash deploy/deploy_cloud_run.sh
```

---

<p align="center">
  <strong>Memories</strong> — <em>Keep their voice alive. Keep every word true.</em>
</p>
