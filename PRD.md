# Memories — Product & Technical Requirements Document (PRD)

**Document Version:** 1.0  
**Project Name:** Memories — Consent-Locked Multimodal Digital Legacy Vault  
**Hackathon Event:** JustBuildLah with Gemini for Everyone (Singapore)  
**Target Deployment:** Google Cloud Run (`asia-southeast1`, Singapore)  
**Repository Architecture:** Full-Stack Monorepo (`backend/` FastAPI + `frontend/` Next.js)

---

## 1. Executive Summary & System Purpose

**Memories** is a consent-locked, multimodal digital legacy vault engineered to preserve real personal artifacts—verified physical locations, authenticated photographs, and spoken life reflections—while replicating both the creator's **acoustic voice** and **authentic speaking style** (idiolect, cadence, phrasing, and Singaporean English nuances). Years later, future children or descendants can hold grounded, spoken conversations with their ancestor's preserved digital vault.

### Core Architectural Pillars
1. **Zero-Hallucination Determinism:** Factuality is enforced deterministically in Python code *before* and *after* LLM generation. The persona speaks solely from indexed `MemoryNode` records. Queries outside recorded memories trigger a `BOUNDARY_PIVOT`; queries targeting locked lifecycle capsules trigger a `LOCKED_TEASER` without ever loading secret transcripts or photos into the LLM context window.
2. **Cryptographic & Multimodal Vocal Consent:** Voice cloning requires two 24 kHz, 16-bit mono LINEAR16 WAV recordings (`source_audio` + `consent_audio`). Gemini 2.5 Flash natively verifies live speaker match and verbatim consent script recitation *before* registering a voice identity.
3. **Two-Layer Persona Replication (Voice + Speaking Style):** Combines acoustic voice synthesis (Google Cloud Chirp 3 Instant Custom Voice with SynthID watermarking + automatic ElevenLabs Instant Voice Cloning circuit-breaker fallback) with progressive **Linguistic Idiolect Extraction** (preserving verbatim rhythm, pauses, filler habits, and natural code-switching).
4. **Sub-Second Perceived Latency via Bifurcated SSE:** Decouples fast spatial/visual synchronization (`ui_sync` event @ ~850ms flying Google Maps to exact coordinates, displaying GCS Signed URL photo cards, and showing provenance citations) from **sentence-chunked streaming audio** (`audio_chunk` events @ ~1.3s).

---

## 2. Non-Negotiable Engineering Guardrails

1. **Pluggable Voice API Contract:** Do **NOT** hardcode calls to nonexistent endpoints such as `POST https://generativelanguage.googleapis.com/v1beta/voices` or `gemini-3.8-flash-tts`. All voice enrollment and synthesis must route through the **`VoiceAdapter` / `VoiceOrchestrator`** supporting three providers:
   - **Primary:** `GoogleChirpCustomProvider` (`https://texttospeech.googleapis.com/v1beta1/voices:generateVoiceCloningKey` & `text:synthesize` with automatic SynthID watermarking).
   - **Circuit-Breaker Fallback:** `ElevenLabsFallbackProvider` (`POST /v1/voices/add` & `/v1/text-to-speech/{voice_id}/stream` using `eleven_flash_v2_5`).
   - **Zero-Key Dev Fallback:** `GeminiPreviewTTSProvider` (`gemini-2.5-flash-preview-tts` via `google-genai` SDK) + local synthesized PCM/WAV chime/speech fallback when running completely offline without keys.
2. **Serverless Data Layer:** Use **Cloud Firestore (Native Mode) with Vector Search** and **Google Cloud Storage (GCS)**. Do **NOT** provision Cloud SQL, PostgreSQL, or VPC connectors. Include an automatic `LocalJsonVectorRepository` (JSON + NumPy cosine similarity + local static file serving) controlled via `USE_LOCAL_STORE=true` so the application runs immediately in local development before GCP credentials are attached.
3. **Official GenAI SDK:** Use the current **`google-genai` SDK** (`from google import genai`), **NOT** the deprecated `google-generativeai` library.
   - Default Multimodal & Reasoning Model: `gemini-2.5-flash`
   - Default Vector Embedding Model: `gemini-embedding-001` (`output_dimensionality=768`)

---

## 3. System Architecture & Monorepo Layout

### 3.1 Directory Structure
```text
memories/
├── PRD.md
├── docker-compose.yml
├── backend/
│   ├── Dockerfile                   # python:3.11-slim + ffmpeg installed
│   ├── requirements.txt
│   ├── .env.example
│   └── app/
│       ├── main.py                  # FastAPI app, CORS, Lifespan initialization
│       ├── config.py                # Pydantic Settings, distance thresholds, flags
│       ├── api/
│       │   ├── routes_vault.py      # Vault CRUD, Voice Enrollment, Capsule Unlock, Demo Seed
│       │   ├── routes_ingest.py     # Conversational Multimodal Ingestion (Photo + Voice)
│       │   └── routes_chat.py       # Bifurcated SSE Grounded Conversation Stream
│       ├── schemas/
│       │   ├── vault.py             # VaultProfile, VoiceProfile, SpeakingStyleFingerprint
│       │   ├── memory_node.py       # MemoryNode, PlaceStream, MomentStream, MindsetStream, MilestoneLock
│       │   ├── ingestion.py         # MultimodalExtractionResult
│       │   ├── voice.py             # SynthesisRequest, ProsodyDirective, VoiceEnrollmentResult
│       │   └── llm_outputs.py       # GroundedTurnOutput, SSE Event Schemas
│       └── services/
│           ├── audio_processor.py   # Transcodes WebM/MP3/WAV -> 24kHz 16-bit Mono PCM WAV + SHA-256
│           ├── voice_adapter.py     # Consent Gate + Chirp 3 / ElevenLabs / Gemini TTS Circuit Breaker
│           ├── spatial_service.py   # EXIF GPS parser + Google Places API (Singapore-biased fallback)
│           ├── storage_service.py   # GCS upload + V4 Signed URL generator (with local static fallback)
│           ├── repository.py        # Firestore Vector Search + Local JSON/NumPy repository
│           ├── gatekeeper.py        # Age check, Soft-Intent router, Locked Metadata separation
│           └── rag_engine.py        # Deterministic State Machine, Style Prompt, Sentence-Chunker
└── frontend/
    ├── package.json
    ├── .env.local.example
    └── src/
        ├── app/
        │   ├── page.tsx             # Landing + Mode Selector (Creator Studio vs. Descendant Vault)
        │   ├── creator/page.tsx     # Mode A: Voice Consent Wizard + Conversational Memory Ingestion
        │   └── vault/page.tsx       # Mode B: Spatial Map + Polaroid Artifact Stage + Voice Orb
        ├── components/
        │   ├── VoiceEnrollmentWizard.tsx
        │   ├── ConversationalIngestCard.tsx
        │   ├── SpatialMapStage.tsx  # Google Maps JS w/ smooth pan/zoom fly-to camera transitions
        │   ├── ArtifactPolaroid.tsx # Photo card + Capture Date + Grounded Provenance Badge
        │   ├── TimeCapsuleDrawer.tsx# Displays locked & unlocked capsules + ceremonial unlock trigger
        │   └── WaveformVoiceOrb.tsx # Push-to-talk mic + live Web Audio output visualizer
        └── lib/
            ├── sseClient.ts         # Parses `ui_sync`, `audio_chunk`, `done`, `error` frames
            └── audioQueue.ts        # Gapless sequential playback of streamed base64 audio chunks
```
