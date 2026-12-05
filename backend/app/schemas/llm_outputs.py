from typing import Literal
from pydantic import BaseModel, Field
from app.schemas.memory_node import ResolvedMediaItem


GroundingMode = Literal["EXACT_GROUNDED", "BOUNDARY_PIVOT", "LOCKED_TEASER"]


class GroundedTurnLLMOutput(BaseModel):
    spoken_script: str = Field(
        description="35-85 word spoken response formatted for the ear with natural contractions, '...' micro-pauses, and '—' pivots."
    )
    cited_memory_id: str | None = Field(
        default=None,
        description="Exact memory_id from the unlocked candidate list, or null for LOCKED_TEASER.",
    )


class CitedPlacePayload(BaseModel):
    name: str
    formatted_address: str | None = None
    lat: float
    lng: float
    spatial_significance: str


class CitedMemoryPayload(BaseModel):
    memory_id: str
    title: str
    captured_date: str
    photo_url: str
    media_type: Literal["image", "video"] = "image"
    media_items: list[ResolvedMediaItem] = Field(default_factory=list)
    companions: list[str] = Field(default_factory=list)
    verbatim_transcript: str
    core_life_lesson: str
    place: CitedPlacePayload
    provenance_label: str
    cosine_distance: float | None = None
    was_soft_unlocked: bool = False


class LockedTeaserPayload(BaseModel):
    memory_id: str
    lock_type: str
    milestone_label: str | None = None
    unlock_age: int | None = None
    topic_hint: str | None = None


class UISyncEventPayload(BaseModel):
    mode: GroundingMode
    spoken_script: str
    query_transcript: str
    detected_soft_intents: list[str] = Field(default_factory=list)
    cited_memory: CitedMemoryPayload | None = None
    related_photo_urls: list[str] = Field(default_factory=list)
    locked_teaser: LockedTeaserPayload | None = None


class AudioChunkEventPayload(BaseModel):
    seq: int
    text_segment: str
    mime_type: str
    audio_base64: str


class StreamDoneEventPayload(BaseModel):
    total_chunks: int
    provider_used: str
    synth_id_watermarked: bool
    latency_ui_sync_ms: int | None = None


class ChatStreamRequest(BaseModel):
    query_text: str | None = None
    recipient_age_override: int | None = None
