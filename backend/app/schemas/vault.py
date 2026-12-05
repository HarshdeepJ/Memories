from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field


REQUIRED_CONSENT_SCRIPT = (
    "I am the owner of this voice and I consent to Google using this voice "
    "to create a synthetic voice model."
)


class SpeakingStyleFingerprint(BaseModel):
    pace_wpm: int = 145
    cadence_pattern: str = (
        "Warm, conversational, uses brief reflective pauses before key realizations."
    )
    lexical_quirks: list[str] = Field(default_factory=list)
    forbidden_ai_isms: list[str] = Field(
        default=[
            "delve",
            "tapestry",
            "testament",
            "fondly recall",
            "moreover",
            "in conclusion",
        ]
    )
    verbatim_few_shot_samples: list[str] = Field(default_factory=list)


class VoiceProfile(BaseModel):
    status: Literal["UNENROLLED", "CONSENT_LOCKED", "REVOKED"] = "UNENROLLED"
    consent_script_version: str = "google_v1_2026"
    source_audio_uri: str | None = None
    consent_audio_uri: str | None = None
    consent_audio_sha256: str | None = None
    consent_transcript: str | None = None
    primary_provider: Literal[
        "google_chirp_custom", "elevenlabs_fallback", "gemini_preview"
    ] = "elevenlabs_fallback"
    google_voice_key: str | None = None
    elevenlabs_voice_id: str | None = None
    synth_id_watermarked: bool = True
    enrolled_at: datetime | None = None


class VaultProfile(BaseModel):
    vault_id: str
    creator_name: str
    recipient_name: str = "everyone I know"
    recipient_dob: date = Field(default_factory=lambda: date(2000, 1, 1))
    voice_profile: VoiceProfile = Field(default_factory=VoiceProfile)
    speaking_style: SpeakingStyleFingerprint = Field(
        default_factory=SpeakingStyleFingerprint
    )


class CreateVaultRequest(BaseModel):
    vault_id: str | None = None
    creator_name: str
    recipient_name: str = "everyone I know"
    recipient_dob: date = Field(default_factory=lambda: date(2000, 1, 1))
