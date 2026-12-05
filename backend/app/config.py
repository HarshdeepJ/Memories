from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Google / Gemini Configuration
    gemini_api_key: str = ""
    google_cloud_project: str = ""
    google_application_credentials: str = ""
    google_cloud_region: str = "asia-southeast1"
    gcs_bucket_name: str = "memories-vault-sg"
    google_maps_api_key: str = ""

    # Models (Official google-genai SDK)
    gemini_reasoning_model: str = "gemini-2.5-flash"
    gemini_live_model: str = "gemini-2.5-flash-native-audio-preview-12-2025"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_preview_tts_model: str = "gemini-2.5-flash-preview-tts"
    embedding_dimensions: int = 768

    # Voice Synthesis Chain (Chirp Custom -> ElevenLabs -> Gemini Preview TTS)
    enable_chirp_custom_voice: bool = False
    elevenlabs_api_key: str = ""

    # Persistence & Deterministic Thresholds
    use_local_store: bool = True
    grounded_distance_threshold: float = 0.32
    locked_teaser_distance_threshold: float = 0.28
    locked_override_unlocked_floor: float = 0.25

    # Local Storage & Serving URLs
    backend_public_url: str = "http://localhost:8000"
    local_data_dir: Path = Path(__file__).resolve().parent.parent / "local_data"

    @property
    def has_live_gemini_key(self) -> bool:
        key = (self.gemini_api_key or "").strip()
        return bool(key) and key not in {"your_gemini_api_key", "changeme", "placeholder"}

    @property
    def has_live_elevenlabs_key(self) -> bool:
        key = (self.elevenlabs_api_key or "").strip()
        return bool(key) and key not in {"your_elevenlabs_api_key", "changeme", "placeholder"}

    @property
    def has_live_maps_key(self) -> bool:
        key = (self.google_maps_api_key or "").strip()
        return bool(key) and key not in {"your_google_maps_server_key", "changeme", "placeholder"}


settings = Settings()
