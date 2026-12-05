from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class PlaceStream(BaseModel):
    place_id: str | None = None
    name: str
    formatted_address: str | None = None
    lat: float
    lng: float
    spatial_significance: str


class MediaItem(BaseModel):
    uri: str
    media_type: Literal["image", "video"] = "image"


class ResolvedMediaItem(BaseModel):
    url: str
    media_type: Literal["image", "video"] = "image"


class MomentStream(BaseModel):
    photo_uri: str = ""
    media_type: Literal["image", "video"] = "image"
    media_items: list[MediaItem] = Field(default_factory=list)
    title: str
    captured_date: str
    companions: list[str] = Field(default_factory=list)


class MindsetStream(BaseModel):
    verbatim_transcript: str
    core_life_lesson: str
    core_values: list[str] = Field(default_factory=list)


class MilestoneLock(BaseModel):
    lock_type: Literal["NONE", "HARD_AGE", "HARD_MANUAL", "SOFT_INTENT"] = "NONE"
    unlock_age: int | None = None
    milestone_label: str | None = None
    soft_intent_tag: str | None = None
    topic_hint: str | None = None
    is_manually_unlocked: bool = False


class MemoryNode(BaseModel):
    memory_id: str
    vault_id: str
    created_at: datetime
    chronological_decade: str
    place: PlaceStream
    moment: MomentStream
    mindset: MindsetStream
    milestone_lock: MilestoneLock = Field(default_factory=MilestoneLock)
    embedding_summary: str
    embedding: list[float]


class MaskedMemorySummary(BaseModel):
    """Safe representation for GET /vaults/{vault_id} that never leaks locked secrets."""
    memory_id: str
    vault_id: str
    created_at: datetime
    chronological_decade: str
    is_locked: bool
    milestone_lock: MilestoneLock
    # Populated ONLY when unlocked:
    title: str | None = None
    captured_date: str | None = None
    photo_url: str | None = None
    media_type: Literal["image", "video"] = "image"
    media_items: list[ResolvedMediaItem] = Field(default_factory=list)
    place: PlaceStream | None = None
    companions: list[str] = Field(default_factory=list)
    core_life_lesson: str | None = None
    core_values: list[str] = Field(default_factory=list)
    verbatim_transcript: str | None = None


class LockedCapsuleMetadata(BaseModel):
    """Strictly isolated metadata for Query B — never holds transcripts or photos."""
    memory_id: str
    lock_type: Literal["HARD_AGE", "HARD_MANUAL", "SOFT_INTENT"]
    milestone_label: str | None = None
    unlock_age: int | None = None
    soft_intent_tag: str | None = None
    topic_hint: str | None = None
