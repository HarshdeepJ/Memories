import asyncio
import base64
import json
import logging
import re
import time
from typing import AsyncIterator
from google.genai import types

from app.config import settings
from app.schemas.llm_outputs import (
    AudioChunkEventPayload,
    CitedMemoryPayload,
    CitedPlacePayload,
    GroundedTurnLLMOutput,
    GroundingMode,
    LockedTeaserPayload,
    StreamDoneEventPayload,
    UISyncEventPayload,
)
from app.schemas.memory_node import (
    LockedCapsuleMetadata,
    MemoryNode,
    ResolvedMediaItem,
)
from app.schemas.vault import VaultProfile
from app.services.gatekeeper import (
    compute_recipient_age,
    detect_soft_intents,
    run_gatekeeper_dual_retrieval,
)
from app.services.genai_client import genai_manager
from app.services.media_processor import extract_video_keyframes, is_video_uri_or_mime
from app.services.storage_service import storage_service
from app.services.voice_adapter import voice_orchestrator

logger = logging.getLogger(__name__)


def determine_grounding_state(
    unlocked_hits: list[tuple[MemoryNode, float]],
    locked_hits: list[tuple[LockedCapsuleMetadata, float]],
    grounded_threshold: float | None = None,
) -> tuple[GroundingMode, list[tuple[MemoryNode, float]], LockedCapsuleMetadata | None]:
    """
    Stage 3 — Deterministic Python State Machine:
      - LOCKED_TEASER: locked_distance <= 0.28 while best_unlocked_distance > 0.25
      - EXACT_GROUNDED: best_unlocked_distance <= GROUNDED_DISTANCE_THRESHOLD (0.32)
      - BOUNDARY_PIVOT: best_unlocked_distance > GROUNDED_DISTANCE_THRESHOLD (0.32)
    """
    threshold = (
        grounded_threshold
        if grounded_threshold is not None
        else settings.grounded_distance_threshold
    )
    best_unlocked_dist = unlocked_hits[0][1] if unlocked_hits else 2.0
    best_locked_dist = locked_hits[0][1] if locked_hits else 2.0

    if (
        locked_hits
        and best_locked_dist <= settings.locked_teaser_distance_threshold
        and best_unlocked_dist > settings.locked_override_unlocked_floor
    ):
        return "LOCKED_TEASER", [], locked_hits[0][0]

    if unlocked_hits and best_unlocked_dist <= threshold:
        return "EXACT_GROUNDED", unlocked_hits, None

    pivot_list = [unlocked_hits[0]] if unlocked_hits else []
    return "BOUNDARY_PIVOT", pivot_list, None


def split_for_fast_first_audio(spoken_script: str) -> list[str]:
    """
    Stage 5 — Sentence-Chunked Audio Streaming:
    Splits spoken_script at the first short clause/sentence boundary (`. `, `? `, `! `, `...`, `—`)
    so the opening 5–14 words synthesize in <450ms, then splits remaining text into natural sentences.
    """
    text = re.sub(r"\s+", " ", (spoken_script or "").strip())
    if not text:
        return []

    # Find early clause boundary between word 4 and word 15 for ultra-fast first audio chunk
    clause_pattern = re.compile(r"(\.\.\.|—|[.?!])\s+")
    first_chunk: str | None = None
    remainder = text

    for match in clause_pattern.finditer(text):
        end_idx = match.end()
        prefix = text[:end_idx].strip()
        word_count = len(prefix.split())
        if 4 <= word_count <= 16:
            first_chunk = prefix
            remainder = text[end_idx:].strip()
            break

    chunks: list[str] = []
    if first_chunk:
        chunks.append(first_chunk)

    if remainder:
        sentences = re.split(r"(?<=[.?!])\s+", remainder)
        buf = ""
        for s in sentences:
            s = s.strip()
            if not s:
                continue
            if not buf:
                buf = s
            elif len((buf + " " + s).split()) <= 26:
                buf = f"{buf} {s}"
            else:
                chunks.append(buf)
                buf = s
        if buf:
            chunks.append(buf)

    return chunks or [text]


def _scrub_forbidden_ai_isms(text: str, forbidden: list[str]) -> str:
    cleaned = text
    for phrase in forbidden:
        cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _offline_style_response(
    mode: GroundingMode,
    query_text: str,
    vault: VaultProfile,
    candidates: list[tuple[MemoryNode, float]],
    locked_meta: LockedCapsuleMetadata | None,
) -> GroundedTurnLLMOutput:
    """
    Deterministic zero-key local fallback that speaks strictly from the retrieved
    unlocked MemoryNode (or locked teaser metadata) in authentic Singaporean cadence.
    """
    recipient = vault.recipient_name
    if mode == "LOCKED_TEASER" and locked_meta is not None:
        label = locked_meta.milestone_label or (
            f"Age {locked_meta.unlock_age}" if locked_meta.unlock_age else "that special milestone"
        )
        script = (
            f"Eh {recipient}... I actually recorded something very close to my heart for {label} lah — "
            f"cannot anyhow open early hor! Promise me you'll wait until the day arrives... "
            f"when you unlock that capsule, my whole story will be waiting right here for you."
        )
        return GroundedTurnLLMOutput(spoken_script=script, cited_memory_id=None)

    if mode == "BOUNDARY_PIVOT":
        if candidates:
            pivot_node = candidates[0][0]
            script = (
                f"Haha, honestly {recipient}... I never did that one lah — not in my recorded memories anyway! "
                f"Closest thing I actually kept for you was back at {pivot_node.place.name} ({pivot_node.moment.captured_date}) — "
                f"{pivot_node.mindset.core_life_lesson}"
            )
            return GroundedTurnLLMOutput(
                spoken_script=script, cited_memory_id=pivot_node.memory_id
            )
        return GroundedTurnLLMOutput(
            spoken_script=(
                f"Honestly {recipient}... I didn't record a memory about that lah — "
                f"ask me about the places and moments we saved together in Singapore!"
            ),
            cited_memory_id=None,
        )

    # EXACT_GROUNDED
    top_node = candidates[0][0]
    transcript_snippet = top_node.mindset.verbatim_transcript.strip()
    words = transcript_snippet.split()
    if len(words) > 68:
        transcript_snippet = " ".join(words[:65]) + "..."
    return GroundedTurnLLMOutput(
        spoken_script=transcript_snippet,
        cited_memory_id=top_node.memory_id,
    )


async def generate_grounded_turn(
    mode: GroundingMode,
    query_text: str,
    vault: VaultProfile,
    candidates: list[tuple[MemoryNode, float]],
    locked_meta: LockedCapsuleMetadata | None,
) -> GroundedTurnLLMOutput:
    style = vault.speaking_style
    few_shots = "\n".join(f'- "{s}"' for s in style.verbatim_few_shot_samples[:6])
    quirks = ", ".join(style.lexical_quirks) or "natural conversational cadence"
    forbidden = ", ".join(style.forbidden_ai_isms)

    is_general_audience = vault.recipient_name.strip().lower() in (
        "everyone",
        "everyone i know",
    )
    audience_desc = (
        "the people who know and care about you (do not address a single specific name)"
        if is_general_audience
        else vault.recipient_name
    )

    if mode == "LOCKED_TEASER" and locked_meta is not None:
        context_block = json.dumps(locked_meta.model_dump(), indent=2)
        mode_instruction = (
            "MODE = LOCKED_TEASER. A sealed milestone capsule matched this question! "
            "Warmly tell the listener you recorded a special capsule for this exact milestone "
            "(mention `milestone_label` or `unlock_age`), gently tease them not to peek early, "
            "and NEVER invent or guess secret details. Set `cited_memory_id` to null."
        )
    elif mode == "BOUNDARY_PIVOT":
        serialized_nodes = [
            {
                "memory_id": n.memory_id,
                "title": n.moment.title,
                "captured_date": n.moment.captured_date,
                "place": n.place.model_dump(),
                "companions": n.moment.companions,
                "verbatim_transcript": n.mindset.verbatim_transcript,
                "core_life_lesson": n.mindset.core_life_lesson,
            }
            for n, _ in candidates
        ]
        context_block = json.dumps(serialized_nodes, indent=2)
        mode_instruction = (
            "MODE = BOUNDARY_PIVOT. The listener asked about something OUTSIDE your recorded memories. "
            "First, warmly and honestly say you didn't record that (zero fabrication!). "
            "Then naturally pivot to the closest real memory in JSON: mention where you were ('I was at...'), "
            "notice a brief genuine detail about the surroundings/weather from the attached photograph if present, "
            "and share that stored experience. Set `cited_memory_id` to its `memory_id`."
        )
    else:
        serialized_nodes = [
            {
                "memory_id": n.memory_id,
                "title": n.moment.title,
                "captured_date": n.moment.captured_date,
                "place": n.place.model_dump(),
                "companions": n.moment.companions,
                "verbatim_transcript": n.mindset.verbatim_transcript,
                "core_life_lesson": n.mindset.core_life_lesson,
            }
            for n, _ in candidates
        ]
        context_block = json.dumps(serialized_nodes, indent=2)
        mode_instruction = (
            "MODE = EXACT_GROUNDED. Answer strictly from the unlocked MemoryNode JSON AND the attached photograph. "
            "Follow this natural spoken storytelling flow:\n"
            "1. Open by grounding where you were (e.g., 'I was at [place.name]...').\n"
            "2. Look closely at the attached photograph and briefly describe genuine visual details you see — "
            "the surroundings, lighting, atmosphere, and weather from the image itself.\n"
            "3. Flow warmly into sharing the stored personal experience and reflection from the MemoryNode.\n"
            "Never invent people, dates, or events not in the JSON or visible in the image. "
            "Set `cited_memory_id` to the primary MemoryNode you draw from."
        )

    system_prompt = f"""You are preserving and speaking as {vault.creator_name}, talking warmly to {audience_desc}.
{mode_instruction}

SPEAKING STYLE FINGERPRINT:
- Cadence: {style.cadence_pattern} (~{style.pace_wpm} WPM)
- Natural lexical quirks (use organically, never caricature): {quirks}
- Forbidden AI cliches (NEVER use these words): {forbidden}
- Verbatim voice samples from {vault.creator_name}:
{few_shots}

FORMAT FOR THE EAR:
- Length: 55 to 105 words.
- Use natural spoken contractions, `...` gentle pauses, and `—` reflective pivots so the opening clause (6–14 words) ends cleanly on punctuation."""

    user_prompt = f"""Listener Question: "{query_text}"

Grounded Vault Context:
{context_block}"""

    contents: list = [user_prompt]
    # Attach ALL photos & video keyframes of the primary memory (up to 4 frames total)
    # so Gemini observes real surroundings, lighting, and weather across the whole moment!
    if mode != "LOCKED_TEASER" and candidates:
        primary_node = candidates[0][0]
        uris_to_load: list[tuple[str, str]] = []
        if primary_node.moment.media_items:
            for item in primary_node.moment.media_items:
                if item.uri:
                    uris_to_load.append((item.uri, item.media_type))
        elif primary_node.moment.photo_uri:
            uris_to_load.append(
                (primary_node.moment.photo_uri, primary_node.moment.media_type)
            )

        frame_budget = 4
        for uri, mtype in uris_to_load:
            if frame_budget <= 0:
                break
            loaded_media = await storage_service.read_bytes(uri)
            if loaded_media is None:
                continue
            media_bytes, media_mime = loaded_media
            if mtype == "video" or is_video_uri_or_mime(uri, media_mime):
                per_vid = min(2, frame_budget)
                frames = await extract_video_keyframes(media_bytes, uri, max_frames=per_vid)
                for fb in frames:
                    contents.append(types.Part.from_bytes(data=fb, mime_type="image/jpeg"))
                    frame_budget -= 1
            else:
                contents.append(types.Part.from_bytes(data=media_bytes, mime_type=media_mime))
                frame_budget -= 1

    llm_out = await genai_manager.generate_structured(
        contents=contents,
        response_schema=GroundedTurnLLMOutput,
        system_instruction=system_prompt,
        temperature=0.35,
    )
    if llm_out is None:
        llm_out = _offline_style_response(mode, query_text, vault, candidates, locked_meta)

    # Deterministic Post-Generation Guardrails in Python
    llm_out.spoken_script = _scrub_forbidden_ai_isms(
        llm_out.spoken_script, style.forbidden_ai_isms
    )

    if mode == "LOCKED_TEASER":
        llm_out.cited_memory_id = None
    elif candidates:
        valid_ids = {n.memory_id for n, _ in candidates}
        if llm_out.cited_memory_id not in valid_ids:
            llm_out.cited_memory_id = candidates[0][0].memory_id
    else:
        llm_out.cited_memory_id = None

    return llm_out


def _sse_frame(event_name: str, data_dict: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data_dict, ensure_ascii=False)}\n\n"


async def stream_grounded_conversation(
    repository,
    vault: VaultProfile,
    query_text: str | None = None,
    query_audio_bytes: bytes | None = None,
    query_audio_filename: str = "query.webm",
    recipient_age_override: int | None = None,
) -> AsyncIterator[str]:
    """
    Full Read Pipeline (Stages 1–5) emitting bifurcated SSE frames:
      1. `event: ui_sync` (spatial map fly-to + signed Polaroid photo + provenance badge)
      2. `event: audio_chunk` (sentence-chunked base64 audio frames)
      3. `event: done`
    """
    t0 = time.perf_counter()

    # Stage 1: Query Normalization, Soft-Intent Router & Embedding
    normalized_query = (query_text or "").strip()
    if not normalized_query and query_audio_bytes:
        from app.services.audio_processor import sanitize_to_24khz_mono_wav

        wav_bytes, _ = await sanitize_to_24khz_mono_wav(
            query_audio_bytes, query_audio_filename
        )
        transcribed = await genai_manager.transcribe_audio(wav_bytes)
        normalized_query = transcribed or "Tell me about one of your favorite memories in Singapore."

    if not normalized_query:
        yield _sse_frame("error", {"detail": "Empty query provided."})
        return

    detected_intents = detect_soft_intents(normalized_query)
    query_embedding = await genai_manager.embed_text(
        normalized_query, task_type="RETRIEVAL_QUERY"
    )
    recipient_age = compute_recipient_age(vault.recipient_dob, recipient_age_override)

    # Stage 2: Deterministic Milestone Gatekeeper & Dual Retrieval
    unlocked_hits, locked_hits = await run_gatekeeper_dual_retrieval(
        repository=repository,
        vault_id=vault.vault_id,
        query_embedding=query_embedding,
        recipient_age=recipient_age,
        detected_soft_intents=detected_intents,
        top_k=3,
    )

    # Stage 3: Deterministic Python State Machine
    mode, active_candidates, locked_meta = determine_grounding_state(
        unlocked_hits, locked_hits
    )

    # Stage 4: Concurrent Grounded LLM Generation + Photo V4 Signed URL Pre-Resolution
    signed_url_tasks = [
        storage_service.resolve_signed_url(node.moment.photo_uri)
        for node, _ in active_candidates
    ]
    llm_task = generate_grounded_turn(
        mode=mode,
        query_text=normalized_query,
        vault=vault,
        candidates=active_candidates,
        locked_meta=locked_meta,
    )
    gathered = await asyncio.gather(llm_task, *signed_url_tasks)
    turn_output: GroundedTurnLLMOutput = gathered[0]
    signed_urls: list[str] = list(gathered[1:])

    url_by_id = {
        node.memory_id: signed_urls[i] for i, (node, _) in enumerate(active_candidates)
    }
    node_dist_by_id = {node.memory_id: dist for node, dist in active_candidates}

    cited_payload: CitedMemoryPayload | None = None
    cited_media_urls: list[str] = []
    if turn_output.cited_memory_id and turn_output.cited_memory_id in node_dist_by_id:
        chosen_node = next(
            n for n, _ in active_candidates if n.memory_id == turn_output.cited_memory_id
        )
        chosen_dist = node_dist_by_id[chosen_node.memory_id]
        was_soft = (
            chosen_node.milestone_lock.lock_type == "SOFT_INTENT"
            and not chosen_node.milestone_lock.is_manually_unlocked
            and chosen_node.milestone_lock.soft_intent_tag in detected_intents
        )
        synth_tag = (
            "SynthID Verified"
            if vault.voice_profile.synth_id_watermarked
            else "Consent-Locked Voice"
        )
        if mode == "EXACT_GROUNDED":
            prov_label = f"Grounded in voice reflection • {synth_tag}"
        else:
            prov_label = f"Unrecorded Topic — Pivoted to Memory #{chosen_node.memory_id}"

        resolved_media_items: list[ResolvedMediaItem] = []
        if chosen_node.moment.media_items:
            urls = await asyncio.gather(
                *[
                    storage_service.resolve_signed_url(it.uri)
                    for it in chosen_node.moment.media_items
                    if it.uri
                ]
            )
            idx_u = 0
            for it in chosen_node.moment.media_items:
                if not it.uri:
                    continue
                u = urls[idx_u]
                idx_u += 1
                mtype = (
                    "video"
                    if (it.media_type == "video" or is_video_uri_or_mime(it.uri))
                    else "image"
                )
                resolved_media_items.append(ResolvedMediaItem(url=u, media_type=mtype))
        elif url_by_id.get(chosen_node.memory_id):
            u = url_by_id[chosen_node.memory_id]
            mtype = (
                "video"
                if (
                    chosen_node.moment.media_type == "video"
                    or is_video_uri_or_mime(chosen_node.moment.photo_uri)
                )
                else "image"
            )
            resolved_media_items.append(ResolvedMediaItem(url=u, media_type=mtype))

        cited_media_urls = [item.url for item in resolved_media_items if item.url]
        primary_url = cited_media_urls[0] if cited_media_urls else ""
        primary_mtype = resolved_media_items[0].media_type if resolved_media_items else "image"

        cited_payload = CitedMemoryPayload(
            memory_id=chosen_node.memory_id,
            title=chosen_node.moment.title,
            captured_date=chosen_node.moment.captured_date,
            photo_url=primary_url,
            media_type=primary_mtype,
            media_items=resolved_media_items,
            companions=chosen_node.moment.companions,
            verbatim_transcript=chosen_node.mindset.verbatim_transcript,
            core_life_lesson=chosen_node.mindset.core_life_lesson,
            place=CitedPlacePayload(
                name=chosen_node.place.name,
                formatted_address=chosen_node.place.formatted_address,
                lat=chosen_node.place.lat,
                lng=chosen_node.place.lng,
                spatial_significance=chosen_node.place.spatial_significance,
            ),
            provenance_label=prov_label,
            cosine_distance=round(chosen_dist, 4),
            was_soft_unlocked=was_soft,
        )

    teaser_payload: LockedTeaserPayload | None = None
    if mode == "LOCKED_TEASER" and locked_meta is not None:
        teaser_payload = LockedTeaserPayload(
            memory_id=locked_meta.memory_id,
            lock_type=locked_meta.lock_type,
            milestone_label=locked_meta.milestone_label,
            unlock_age=locked_meta.unlock_age,
            topic_hint=locked_meta.topic_hint,
        )

    related_photos = list(
        dict.fromkeys(cited_media_urls + [u for u in signed_urls if u])
    )

    ui_sync_event = UISyncEventPayload(
        mode=mode,
        spoken_script=turn_output.spoken_script,
        query_transcript=normalized_query,
        detected_soft_intents=detected_intents,
        cited_memory=cited_payload,
        related_photo_urls=related_photos,
        locked_teaser=teaser_payload,
    )
    ui_sync_ms = int((time.perf_counter() - t0) * 1000)

    # Emit SSE Event 1 (`ui_sync`) IMMEDIATELY before audio synthesis!
    yield _sse_frame("ui_sync", ui_sync_event.model_dump())

    # Stage 5: Sentence-Chunked Audio Streaming (`audio_chunk`)
    script_chunks = split_for_fast_first_audio(turn_output.spoken_script)
    total_emitted = 0
    final_provider = vault.voice_profile.primary_provider
    final_watermarked = vault.voice_profile.synth_id_watermarked

    async for seq, seg_text, audio_bytes, mime_type, provider_used, synth_id in voice_orchestrator.stream_speech(
        script_chunks, vault.voice_profile
    ):
        chunk_payload = AudioChunkEventPayload(
            seq=seq,
            text_segment=seg_text,
            mime_type=mime_type,
            audio_base64=base64.b64encode(audio_bytes).decode("ascii"),
        )
        final_provider = provider_used
        final_watermarked = synth_id
        total_emitted += 1
        yield _sse_frame("audio_chunk", chunk_payload.model_dump())

    done_payload = StreamDoneEventPayload(
        total_chunks=total_emitted,
        provider_used=final_provider,
        synth_id_watermarked=final_watermarked,
        latency_ui_sync_ms=ui_sync_ms,
    )
    yield _sse_frame("done", done_payload.model_dump())
