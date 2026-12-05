from typing import Literal
from pydantic import BaseModel, Field
from app.schemas.vault import SpeakingStyleFingerprint, VoiceProfile


class ProsodyDirective(BaseModel):
    stability: float = 0.45
    similarity_boost: float = 0.85
    style: float = 0.35
    speaking_rate: float = 1.0


class SynthesisRequest(BaseModel):
    text_chunk: str
    voice_profile: VoiceProfile
    prosody: ProsodyDirective = Field(default_factory=ProsodyDirective)


class ConsentVerificationLLMOutput(BaseModel):
    consent_transcript: str
    script_matches_required: bool
    script_match_score: float = Field(ge=0.0, le=1.0)
    same_live_human_speaker: bool
    speaker_confidence: float = Field(ge=0.0, le=1.0)
    rejection_reason: str | None = None
    pace_wpm: int = 145
    cadence_pattern: str = (
        "Warm, conversational, uses brief reflective pauses before key realizations."
    )
    observed_lexical_quirks: list[str] = Field(default_factory=list)
    initial_verbatim_quote: str = ""


class VoiceEnrollmentResult(BaseModel):
    vault_id: str
    status: Literal["CONSENT_LOCKED", "REJECTED"]
    consent_audio_sha256: str
    consent_transcript: str
    speaker_verified: bool
    script_verified: bool
    sanitized_format: str = "24kHz 16-bit Mono LINEAR16 PCM WAV"
    primary_provider: Literal[
        "google_chirp_custom", "elevenlabs_fallback", "gemini_preview"
    ]
    synth_id_watermarked: bool
    voice_profile: VoiceProfile
    speaking_style: SpeakingStyleFingerprint
