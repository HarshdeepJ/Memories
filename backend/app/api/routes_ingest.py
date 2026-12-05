import asyncio
from datetime import datetime, timezone
import json
import re
import uuid
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from google.genai import types

from app.schemas.ingestion import MultimodalExtractionResult
from app.schemas.memory_node import (
    MediaItem,
    MemoryNode,
    MilestoneLock,
    MindsetStream,
    MomentStream,
)
from app.services.audio_processor import sanitize_to_24khz_mono_wav
from app.services.genai_client import genai_manager
from app.services.media_processor import extract_video_keyframes, is_video_uri_or_mime
from app.services.repository import repository
from app.services.spatial_service import SINGAPORE_LANDMARKS, spatial_service
from app.services.storage_service import storage_service

router = APIRouter(prefix="/api/v1", tags=["ingestion"])


def _infer_decade(captured_date: str) -> str:
    match = re.match(r"^(\d{4})", captured_date or "")
    if match:
        yr = int(match.group(1))
        return f"{(yr // 10) * 10}s"
    return f"{(datetime.now(timezone.utc).year // 10) * 10}s"


def _offline_multimodal_extraction(
    text_reflection: str | None, exif_meta: dict
) -> MultimodalExtractionResult:
    """Zero-key local extraction fallback preserving verbatim style & landmarks."""
    transcript = (
        text_reflection.strip()
        if text_reflection and text_reflection.strip()
        else "Looking back at this moment, the atmosphere and the company made the whole day unforgettable."
    )
    low = transcript.lower()
    detected_place = "Singapore"
    for landmark_key, info in SINGAPORE_LANDMARKS.items():
        if landmark_key in low:
            detected_place = info["name"]
            break

    quirks = [
        q
        for q in ["lah", "hor", "actually right", "honestly...", "shiok", "sia"]
        if q.replace(".", "") in low
    ]

    first_sentence = re.split(r"(?<=[.?!])\s+", transcript)[0]
    return MultimodalExtractionResult(
        verbatim_transcript=transcript,
        standout_style_quote=first_sentence[:180],
        observed_lexical_quirks=quirks,
        location_search_query=detected_place,
        spatial_significance="Personal moment preserved in the vault.",
        companions=[],
        moment_title=f"Moment at {detected_place.replace(' Singapore', '')}",
        captured_date_hint=exif_meta.get("captured_date")
        or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        core_life_lesson=first_sentence[:180],
        core_values=["memory", "presence"],
        milestone_topic_hint="personal reflection memory",
    )


@router.post("/vaults/{vault_id}/memories/ingest")
async def ingest_multimodal_memory(
    vault_id: str,
    photo: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    voice_memo: UploadFile | None = File(default=None),
    text_reflection: str | None = Form(default=None),
    location_hint: str | None = Form(default=None),
    captured_date_override: str | None = Form(default=None),
    milestone_lock_json: str | None = Form(default=None),
) -> dict:
    """
    Direct multi-media memory ingestion supporting 1 or many photos/videos (`files` or `photo`)
    plus a quick written reflection or voice memo — no live interview required.
    """
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")

    uploads: list[UploadFile] = []
    if files:
        uploads.extend(files)
    if photo is not None:
        uploads.append(photo)

    voice_raw_bytes = await voice_memo.read() if voice_memo is not None else b""
    if not uploads and not voice_raw_bytes and not (text_reflection and text_reflection.strip()):
        raise HTTPException(
            status_code=400,
            detail="Add at least one photo/video or a reflection to save a memory.",
        )

    lock = MilestoneLock()
    if milestone_lock_json:
        try:
            lock = MilestoneLock.model_validate_json(milestone_lock_json)
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid milestone_lock_json: {exc}"
            ) from exc

    # Stage 1: Store all uploaded photos/videos + parse EXIF + extract video keyframes + sanitize optional voice
    media_models: list[MediaItem] = []
    visual_frames: list[tuple[bytes, str]] = []
    first_exif: dict = {}

    for up in uploads:
        raw = await up.read()
        if not raw:
            continue
        fname = up.filename or "artifact.jpg"
        mime = up.content_type or "application/octet-stream"
        is_vid = is_video_uri_or_mime(fname, mime)
        category = "videos" if is_vid else "photos"
        uri = await storage_service.upload_bytes(vault_id, category, fname, raw, mime)
        media_models.append(
            MediaItem(uri=uri, media_type="video" if is_vid else "image")
        )

        if is_vid:
            if len(visual_frames) < 4:
                frames = await extract_video_keyframes(raw, fname, max_frames=2)
                for fb in frames:
                    if len(visual_frames) < 4:
                        visual_frames.append((fb, "image/jpeg"))
        else:
            if not first_exif:
                parsed_exif = await spatial_service.parse_photo_exif(raw)
                if parsed_exif.get("has_gps") or parsed_exif.get("captured_date"):
                    first_exif = parsed_exif
            if len(visual_frames) < 4:
                visual_frames.append(
                    (raw, mime if mime.startswith("image/") else "image/jpeg")
                )

    voice_wav_bytes = b""
    voice_uri: str | None = None
    if voice_raw_bytes:
        voice_wav_bytes, _ = await sanitize_to_24khz_mono_wav(
            voice_raw_bytes, voice_memo.filename if voice_memo else "memo.webm"
        )
        voice_uri = await storage_service.upload_bytes(
            vault_id, "memos", "reflection_24khz.wav", voice_wav_bytes, "audio/wav"
        )

    # Stage 2: Single-Pass Gemini Multimodal Extraction across all photos/video frames + reflection
    prompt_parts: list = [
        f"""Extract a unified personal memory node from these photos/video frames and reflection.
EXIF Metadata: {json.dumps(first_exif)}
Optional Location Hint: {location_hint or 'None'}
Optional Text Reflection: {text_reflection or 'None'}

CRITICAL RULES:
- `verbatim_transcript`: Preserve the creator's own phrasing naturally without sanitizing their voice. If only photos/videos were uploaded without text/audio, describe the scene warmly in first person.
- `location_search_query`: Identify the exact landmark, venue, or city from visual cues, reflection, or location hint.
- `milestone_topic_hint`: 2-4 neutral topic words safe for locked metadata checks."""
    ]
    for fb, fmime in visual_frames:
        prompt_parts.append(types.Part.from_bytes(data=fb, mime_type=fmime))
    if voice_wav_bytes:
        prompt_parts.append(types.Part.from_bytes(data=voice_wav_bytes, mime_type="audio/wav"))

    extracted = await genai_manager.generate_structured(
        contents=prompt_parts,
        response_schema=MultimodalExtractionResult,
        temperature=0.2,
    )
    if extracted is None:
        extracted = _offline_multimodal_extraction(text_reflection, first_exif)

    if location_hint and location_hint.strip():
        extracted.location_search_query = location_hint.strip()

    # Stage 3: Spatial Grounding via Gemini Grounding with Google Maps
    place = await spatial_service.resolve_place(
        location_search_query=extracted.location_search_query,
        spatial_significance=extracted.spatial_significance,
        exif_meta=first_exif,
    )

    captured_date = (
        (captured_date_override or "").strip()
        or first_exif.get("captured_date")
        or extracted.captured_date_hint
        or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    decade = _infer_decade(captured_date)
    if lock.lock_type != "NONE" and not lock.topic_hint:
        lock.topic_hint = extracted.milestone_topic_hint

    # Stage 4: Enriched Vector Indexing & Rolling Style Update
    companions_str = (
        ", ".join(extracted.companions) if extracted.companions else "Solo"
    )
    milestone_part = f" | Milestone: {lock.milestone_label}" if lock.milestone_label else ""
    embedding_summary = (
        f"[Date: {captured_date} | Era: {decade} | Place: {place.name} | With: {companions_str}{milestone_part}] "
        f"Title: {extracted.moment_title}. Reflection: {extracted.verbatim_transcript}. "
        f"Lesson: {extracted.core_life_lesson}"
    )

    embedding = await genai_manager.embed_text(
        embedding_summary, task_type="RETRIEVAL_DOCUMENT"
    )
    meta_emb: list[float] = []
    if lock.lock_type != "NONE":
        meta_text = f"{lock.milestone_label or ''} {lock.topic_hint or ''} {lock.soft_intent_tag or ''}".strip()
        meta_emb = await genai_manager.embed_text(
            meta_text, task_type="RETRIEVAL_DOCUMENT"
        )

    primary_uri = media_models[0].uri if media_models else ""
    primary_mtype = media_models[0].media_type if media_models else "image"

    memory_id = f"mem_{uuid.uuid4().hex[:8]}"
    node = MemoryNode(
        memory_id=memory_id,
        vault_id=vault_id,
        created_at=datetime.now(timezone.utc),
        chronological_decade=decade,
        place=place,
        moment=MomentStream(
            photo_uri=primary_uri,
            media_type=primary_mtype,
            media_items=media_models,
            title=extracted.moment_title,
            captured_date=captured_date,
            companions=extracted.companions,
        ),
        mindset=MindsetStream(
            verbatim_transcript=extracted.verbatim_transcript,
            core_life_lesson=extracted.core_life_lesson,
            core_values=extracted.core_values,
        ),
        milestone_lock=lock,
        embedding_summary=embedding_summary,
        embedding=embedding,
    )
    await repository.save_memory(node, locked_metadata_embedding=meta_emb)

    if extracted.standout_style_quote:
        samples = [
            s
            for s in vault.speaking_style.verbatim_few_shot_samples
            if s != extracted.standout_style_quote
        ]
        samples.insert(0, extracted.standout_style_quote)
        vault.speaking_style.verbatim_few_shot_samples = samples[:6]
    if extracted.observed_lexical_quirks:
        vault.speaking_style.lexical_quirks = list(
            dict.fromkeys(
                vault.speaking_style.lexical_quirks + extracted.observed_lexical_quirks
            )
        )[:10]
    await repository.save_vault(vault)

    signed_urls = await asyncio.gather(
        *[storage_service.resolve_signed_url(it.uri) for it in media_models]
    )
    return {
        "memory": node.model_dump(exclude={"embedding"}, mode="json"),
        "photo_url": signed_urls[0] if signed_urls else "",
        "media_items": [
            {"url": signed_urls[i], "media_type": media_models[i].media_type}
            for i in range(len(media_models))
        ],
        "voice_memo_uri": voice_uri,
        "updated_speaking_style": vault.speaking_style.model_dump(mode="json"),
    }
