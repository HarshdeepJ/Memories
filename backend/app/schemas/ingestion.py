from pydantic import BaseModel, Field


class MultimodalExtractionResult(BaseModel):
    verbatim_transcript: str = Field(
        description="Word-for-word transcript preserving 'lah', 'hor', 'actually right', pauses ('...'), and self-edits without grammar sanitization."
    )
    standout_style_quote: str = Field(
        description="1-2 sentence verbatim quote showcasing authentic cadence and phrasing."
    )
    observed_lexical_quirks: list[str] = Field(
        default_factory=list,
        description="Observed Singlish particles, discourse markers, or rhythm habits.",
    )
    location_search_query: str = Field(
        description="Specific landmark or venue name in Singapore or elsewhere (e.g., 'Marina Barrage Singapore')."
    )
    spatial_significance: str = Field(
        description="Why this place mattered emotionally in the memory."
    )
    companions: list[str] = Field(
        default_factory=list,
        description="People mentioned or present in the memory.",
    )
    moment_title: str = Field(
        description="Warm archival title for the Polaroid card (4-8 words)."
    )
    captured_date_hint: str | None = Field(
        default=None,
        description="ISO YYYY-MM-DD or YYYY-MM if mentioned or inferred, else null.",
    )
    core_life_lesson: str = Field(
        description="Distilled wisdom or life reflection from the story."
    )
    core_values: list[str] = Field(
        default_factory=list,
        description="2-4 core personal values reflected in this memory.",
    )
    milestone_topic_hint: str = Field(
        description="Neutral 2-4 word topic summary safe for locked metadata checks without revealing spoilers."
    )
