import asyncio
import base64
from datetime import datetime, timezone
import json
import logging
import re
import uuid
import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types

from app.config import settings
from app.schemas.ingestion import MultimodalExtractionResult
from app.schemas.memory_node import (
    MediaItem,
    MemoryNode,
    MilestoneLock,
    MindsetStream,
    MomentStream,
)
from app.services.audio_processor import (
    sanitize_to_24khz_mono_wav,
    wrap_pcm16_to_wav,
)
from app.services.gatekeeper import (
    compute_recipient_age,
    detect_soft_intents,
    run_gatekeeper_dual_retrieval,
)
from app.services.genai_client import genai_manager
from app.services.media_processor import extract_video_keyframes, is_video_uri_or_mime
from app.services.rag_engine import determine_grounding_state
from app.services.repository import repository
from app.services.spatial_service import spatial_service
from app.services.storage_service import storage_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["live_creator"])

MAX_VOICE_BUFFER_BYTES = 16000 * 2 * 75  # Up to 75 seconds of 16kHz mono PCM16 active speech


def _infer_decade(captured_date: str) -> str:
    m = re.match(r"^(\d{4})", captured_date or "")
    if m:
        return f"{(int(m.group(1)) // 10) * 10}s"
    return f"{(datetime.now(timezone.utc).year // 10) * 10}s"


def _is_active_speech_frame(pcm16_bytes: bytes) -> bool:
    if len(pcm16_bytes) < 64:
        return False
    arr = np.frombuffer(pcm16_bytes, dtype="<i2").astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(arr * arr)))
    return rms > 0.012


def _build_creator_live_tools() -> list[types.Tool]:
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="request_photo_upload",
                    description=(
                        "Gently opens a media upload area on the creator's screen when "
                        "you ask if they have photos or short videos from this memory to attach."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "prompt_message": types.Schema(
                                type=types.Type.STRING,
                                description="Short warm caption shown on the photo/video drop card.",
                            )
                        },
                        required=["prompt_message"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="save_memory_from_interview",
                    description=(
                        "Saves the discussed memory permanently into the creator's legacy vault "
                        "once you know the story, where it happened, and the takeaway (along with all "
                        "photos/videos and any time-capsule preference the creator shared)."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "moment_title": types.Schema(
                                type=types.Type.STRING,
                                description="Warm 4-8 word archival title for this memory.",
                            ),
                            "location_name": types.Schema(
                                type=types.Type.STRING,
                                description="Specific place, venue, or city where this happened.",
                            ),
                            "spatial_significance": types.Schema(
                                type=types.Type.STRING,
                                description="Why this place mattered emotionally.",
                            ),
                            "captured_date": types.Schema(
                                type=types.Type.STRING,
                                description="Approximate date or year (YYYY-MM-DD, YYYY-MM, or YYYY).",
                            ),
                            "companions": types.Schema(
                                type=types.Type.ARRAY,
                                items=types.Schema(type=types.Type.STRING),
                                description="People who were there with the creator.",
                            ),
                            "core_life_lesson": types.Schema(
                                type=types.Type.STRING,
                                description="Core reflection or wisdom the creator wants to pass down.",
                            ),
                            "core_values": types.Schema(
                                type=types.Type.ARRAY,
                                items=types.Schema(type=types.Type.STRING),
                                description="2-4 personal values reflected in the story.",
                            ),
                            "lock_type": types.Schema(
                                type=types.Type.STRING,
                                description="One of NONE, HARD_AGE, HARD_MANUAL, SOFT_INTENT.",
                            ),
                            "milestone_label": types.Schema(
                                type=types.Type.STRING,
                                description="Optional label if locked, e.g., 'Open on your Wedding Day'.",
                            ),
                            "unlock_age": types.Schema(
                                type=types.Type.INTEGER,
                                description="Optional unlock age if lock_type is HARD_AGE.",
                            ),
                            "soft_intent_tag": types.Schema(
                                type=types.Type.STRING,
                                description="Optional emotional trigger tag if SOFT_INTENT (feeling_lost, graduating, heartbreak, career_doubt, parenting).",
                            ),
                        },
                        required=[
                            "moment_title",
                            "location_name",
                            "spatial_significance",
                            "core_life_lesson",
                        ],
                    ),
                ),
            ]
        )
    ]


@router.websocket("/vaults/{vault_id}/live/creator")
async def creator_live_session(websocket: WebSocket, vault_id: str) -> None:
    """
    Bidirectional Gemini Live Native Audio WebSocket for Mode A (Creator Studio).
    - Supports MULTIPLE photos and videos per memory.
    - Buffers clean active speech from the creator's mic for accurate transcription
      and optional reuse during Voice Consent enrollment.
    - Auto-preserves any unsaved memory when the user taps End or disconnects.
    """
    await websocket.accept()

    vault = await repository.get_vault(vault_id)
    if vault is None:
        await websocket.send_json({"type": "error", "detail": f"Vault '{vault_id}' not found."})
        await websocket.close(code=1008)
        return

    if not settings.has_live_gemini_key:
        await websocket.send_json(
            {"type": "error", "detail": "GEMINI_API_KEY is required for Gemini Live voice sessions."}
        )
        await websocket.close(code=1011)
        return

    user_transcript_chunks: list[str] = []
    assistant_transcript_chunks: list[str] = []
    # List of {uri, url, media_type, filename, exif, frames: list[(bytes, mime)]}
    attached_media_items: list[dict] = []
    mic_speech_pcm = bytearray()
    has_unsaved_content = False

    async def _build_clean_creator_wav() -> bytes | None:
        if len(mic_speech_pcm) < 16000 * 2 * 1.2:  # Need at least ~1.2s of active speech
            return None
        raw_16k_wav = wrap_pcm16_to_wav(bytes(mic_speech_pcm), sample_rate=16000)
        try:
            wav_24k, _ = await sanitize_to_24khz_mono_wav(raw_16k_wav, "creator_live.wav")
            return wav_24k
        except Exception:
            return raw_16k_wav

    async def _maybe_save_captured_voice_sample(creator_wav: bytes | None) -> None:
        if not creator_wav or len(creator_wav) < 24000 * 2 * 4:  # At least ~4s of speech
            return
        current_vault = await repository.get_vault(vault_id)
        if current_vault and current_vault.voice_profile.status != "CONSENT_LOCKED":
            uri = await storage_service.upload_bytes(
                vault_id, "voice", "captured_creator_24khz.wav", creator_wav, "audio/wav"
            )
            current_vault.voice_profile.source_audio_uri = uri
            await repository.save_vault(current_vault)

    async def _auto_finalize_unsaved(send_ws_event: bool) -> None:
        nonlocal has_unsaved_content
        if not has_unsaved_content:
            return

        user_text = " ".join(user_transcript_chunks).strip()
        assistant_text = " ".join(assistant_transcript_chunks).strip()
        if not user_text and not attached_media_items and len(mic_speech_pcm) < 16000 * 2 * 2:
            has_unsaved_content = False
            return

        has_unsaved_content = False
        try:
            creator_wav = await _build_clean_creator_wav()
            await _maybe_save_captured_voice_sample(creator_wav)

            saved_node, resolved_media = await _extract_and_persist_from_transcript(
                vault_id=vault_id,
                user_transcript=user_text,
                assistant_transcript=assistant_text,
                attached_media=list(attached_media_items),
                creator_wav_bytes=creator_wav,
            )
            user_transcript_chunks.clear()
            assistant_transcript_chunks.clear()
            attached_media_items.clear()
            mic_speech_pcm.clear()

            if send_ws_event:
                await websocket.send_json(
                    {
                        "type": "memory_saved",
                        "memory": saved_node.model_dump(exclude={"embedding"}, mode="json"),
                        "photo_url": resolved_media[0]["url"] if resolved_media else "",
                        "media_type": resolved_media[0]["media_type"] if resolved_media else "image",
                        "media_items": resolved_media,
                    }
                )
        except Exception as exc:
            logger.exception("Auto save-on-end failed for vault '%s': %s", vault_id, exc)

    audience_phrase = (
        "everyone they know and love"
        if vault.recipient_name.strip().lower() in ("everyone", "everyone i know")
        else vault.recipient_name
    )

    system_instruction = f"""You are a warm, attentive, unhurried oral historian helping {vault.creator_name} preserve real personal memories for {audience_phrase}.

How to guide this voice conversation:
1. Greet {vault.creator_name} briefly and warmly, and invite them to share a memory or life experience they want preserved for {audience_phrase}.
2. Listen closely. Ask ONE gentle, curious follow-up question at a time to understand the experience deeply — where it happened, who was there, what the atmosphere felt like, and what it taught them.
3. Keep your spoken responses concise (1–3 natural sentences) so the conversation feels effortless and human, never robotic or overly formal.
4. Once you understand the story, naturally ask if they have photos or short videos from that moment and call `request_photo_upload` so they can drop one or more in. If they share photos or videos, look closely at them and respond warmly to what you see.
5. Before saving, gently ask if they want this memory open right away or sealed as a time-capsule for a future milestone.
6. When {vault.creator_name} is ready to preserve the memory (or says to save it), call `save_memory_from_interview` with the grounded details."""

    live_client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1beta"},
    )
    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_instruction,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
            )
        ),
        tools=_build_creator_live_tools(),
    )

    try:
        async with live_client.aio.live.connect(
            model=settings.gemini_live_model,
            config=live_config,
        ) as session:
            await websocket.send_json(
                {"type": "ready", "model": settings.gemini_live_model}
            )

            await session.send_client_content(
                turns=types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text="I just opened Creator Studio and I'm ready to talk."
                        )
                    ],
                ),
                turn_complete=True,
            )

            async def _browser_to_gemini() -> None:
                nonlocal has_unsaved_content
                while True:
                    msg = await websocket.receive()
                    if msg.get("type") == "websocket.disconnect":
                        break

                    if msg.get("bytes"):
                        chunk_bytes: bytes = msg["bytes"]
                        if (
                            len(mic_speech_pcm) < MAX_VOICE_BUFFER_BYTES
                            and _is_active_speech_frame(chunk_bytes)
                        ):
                            mic_speech_pcm.extend(chunk_bytes)
                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=chunk_bytes,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    elif msg.get("text"):
                        payload = json.loads(msg["text"])
                        msg_type = payload.get("type")

                        if msg_type == "finish":
                            await websocket.send_json({"type": "saving"})
                            await _auto_finalize_unsaved(send_ws_event=True)
                            await websocket.send_json({"type": "session_ended"})
                            break

                        if msg_type == "remove_media" and payload.get("media_uri"):
                            target_uri = str(payload["media_uri"])
                            attached_media_items[:] = [
                                item for item in attached_media_items if item["uri"] != target_uri
                            ]
                            await websocket.send_json(
                                {
                                    "type": "media_list_updated",
                                    "media_items": [
                                        {
                                            "uri": it["uri"],
                                            "url": it["url"],
                                            "media_type": it["media_type"],
                                        }
                                        for it in attached_media_items
                                    ],
                                }
                            )
                            continue

                        if msg_type == "media_uploaded" and payload.get("media_uri"):
                            m_uri = str(payload["media_uri"])
                            m_type = "video" if payload.get("media_type") == "video" else "image"
                            fname = str(payload.get("filename") or "artifact.mp4")
                            loaded = await storage_service.read_bytes(m_uri)
                            if loaded is None:
                                continue
                            raw_bytes, mime = loaded
                            has_unsaved_content = True

                            if m_type == "video":
                                exif_meta: dict = {}
                                frames = await extract_video_keyframes(raw_bytes, fname, max_frames=3)
                                visual_frames = [(fb, "image/jpeg") for fb in frames]
                                for fb in frames:
                                    await session.send_realtime_input(
                                        media=types.Blob(data=fb, mime_type="image/jpeg")
                                    )
                                notice_text = "I just added a short video clip to this memory."
                            else:
                                exif_meta = await spatial_service.parse_photo_exif(raw_bytes)
                                visual_frames = [(raw_bytes, mime)]
                                await session.send_realtime_input(
                                    media=types.Blob(data=raw_bytes, mime_type=mime)
                                )
                                notice_text = "I just added a photo to this memory."

                            signed = await storage_service.resolve_signed_url(m_uri)
                            attached_media_items.append(
                                {
                                    "uri": m_uri,
                                    "url": signed,
                                    "media_type": m_type,
                                    "filename": fname,
                                    "exif": exif_meta,
                                    "frames": visual_frames,
                                }
                            )

                            await session.send_client_content(
                                turns=types.Content(
                                    role="user",
                                    parts=[types.Part.from_text(text=notice_text)],
                                ),
                                turn_complete=True,
                            )
                            await websocket.send_json(
                                {
                                    "type": "photo_attached",
                                    "photo_url": signed,
                                    "media_type": m_type,
                                    "media_items": [
                                        {
                                            "uri": it["uri"],
                                            "url": it["url"],
                                            "media_type": it["media_type"],
                                        }
                                        for it in attached_media_items
                                    ],
                                }
                            )

            async def _gemini_to_browser() -> None:
                nonlocal has_unsaved_content
                while True:
                    async for response in session.receive():
                        server_content = getattr(response, "server_content", None)
                        if server_content is not None:
                            if getattr(server_content, "interrupted", False):
                                await websocket.send_json({"type": "interrupted"})

                            in_tx = getattr(server_content, "input_transcription", None)
                            if in_tx and getattr(in_tx, "text", None):
                                text_piece = in_tx.text
                                user_transcript_chunks.append(text_piece)
                                has_unsaved_content = True
                                await websocket.send_json(
                                    {"type": "transcript", "role": "user", "text": text_piece}
                                )

                            out_tx = getattr(server_content, "output_transcription", None)
                            if out_tx and getattr(out_tx, "text", None):
                                assistant_transcript_chunks.append(out_tx.text)
                                await websocket.send_json(
                                    {
                                        "type": "transcript",
                                        "role": "assistant",
                                        "text": out_tx.text,
                                    }
                                )

                            model_turn = getattr(server_content, "model_turn", None)
                            if model_turn and getattr(model_turn, "parts", None):
                                for part in model_turn.parts:
                                    inline = getattr(part, "inline_data", None)
                                    if inline and getattr(inline, "data", None):
                                        await websocket.send_json(
                                            {
                                                "type": "audio",
                                                "data_base64": base64.b64encode(
                                                    inline.data
                                                ).decode("ascii"),
                                                "sample_rate": 24000,
                                            }
                                        )

                        tool_call = getattr(response, "tool_call", None)
                        if tool_call and getattr(tool_call, "function_calls", None):
                            func_responses: list[types.FunctionResponse] = []
                            for fc in tool_call.function_calls:
                                args = dict(fc.args or {})
                                if fc.name == "request_photo_upload":
                                    prompt_msg = args.get(
                                        "prompt_message",
                                        "Add photos or short videos from this moment if you have any.",
                                    )
                                    await websocket.send_json(
                                        {
                                            "type": "request_photo",
                                            "prompt_message": prompt_msg,
                                        }
                                    )
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc.name,
                                            response={"status": "media_upload_prompt_displayed"},
                                        )
                                    )

                                elif fc.name == "save_memory_from_interview":
                                    creator_wav = await _build_clean_creator_wav()
                                    await _maybe_save_captured_voice_sample(creator_wav)

                                    clean_transcript = " ".join(user_transcript_chunks).strip()
                                    if creator_wav:
                                        tx = await genai_manager.transcribe_audio(creator_wav)
                                        if tx:
                                            clean_transcript = tx

                                    saved_node, resolved_media = await _persist_interview_memory(
                                        vault_id=vault_id,
                                        args=args,
                                        verbatim_transcript=clean_transcript,
                                        attached_media=list(attached_media_items),
                                    )
                                    user_transcript_chunks.clear()
                                    assistant_transcript_chunks.clear()
                                    attached_media_items.clear()
                                    mic_speech_pcm.clear()
                                    has_unsaved_content = False

                                    await websocket.send_json(
                                        {
                                            "type": "memory_saved",
                                            "memory": saved_node.model_dump(
                                                exclude={"embedding"}, mode="json"
                                            ),
                                            "photo_url": resolved_media[0]["url"] if resolved_media else "",
                                            "media_type": resolved_media[0]["media_type"] if resolved_media else "image",
                                            "media_items": resolved_media,
                                        }
                                    )
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc.name,
                                            response={
                                                "status": "saved",
                                                "memory_id": saved_node.memory_id,
                                                "resolved_place": saved_node.place.name,
                                                "media_count": len(resolved_media),
                                            },
                                        )
                                    )

                            if func_responses:
                                await session.send_tool_response(
                                    function_responses=func_responses
                                )

            t_in = asyncio.create_task(_browser_to_gemini())
            t_out = asyncio.create_task(_gemini_to_browser())
            done, pending = await asyncio.wait(
                {t_in, t_out}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    logger.warning("Gemini Live task ended with error: %s", exc)

    except WebSocketDisconnect:
        logger.info("Creator Live session disconnected for vault '%s'", vault_id)
    except Exception as exc:
        logger.exception("Gemini Live session error: %s", exc)
        try:
            await websocket.send_json({"type": "error", "detail": str(exc)})
        except Exception:
            pass
    finally:
        await _auto_finalize_unsaved(send_ws_event=False)


async def _extract_and_persist_from_transcript(
    vault_id: str,
    user_transcript: str,
    assistant_transcript: str,
    attached_media: list[dict],
    creator_wav_bytes: bytes | None = None,
) -> tuple[MemoryNode, list[dict]]:
    """
    Uses Gemini 3.5 Flash directly on the creator's recorded voice audio + ALL uploaded
    photos/video keyframes to produce a clean, accurate verbatim transcript and MemoryNode.
    """
    first_exif = next((it["exif"] for it in attached_media if it.get("exif")), {})
    prompt = f"""Extract a grounded personal memory record from this live voice interview.

Attached media count: {len(attached_media)} ({[it['media_type'] for it in attached_media]})
Interviewer context:
"{assistant_transcript[:1000]}"

Rough live caption hint (may contain background noise — prefer the attached audio recording if provided):
"{user_transcript[:800]}"

Photo EXIF metadata:
{json.dumps(first_exif)}

Rules:
- `verbatim_transcript`: Transcribe the creator's own spoken words accurately in clean English (preserving natural casual phrasing and pauses, removing background noise or misheard non-English artifacts).
- Identify the specific `location_search_query` mentioned in the conversation or visible across the photos/video frames.
- Extract `moment_title`, `companions`, `core_life_lesson`, `core_values`, `observed_lexical_quirks`, and `spatial_significance`."""

    contents: list = [prompt]
    if creator_wav_bytes:
        contents.append(types.Part.from_bytes(data=creator_wav_bytes, mime_type="audio/wav"))

    # Include up to 5 visual frames across all attached photos & videos
    frame_budget = 5
    for it in attached_media:
        for frame_bytes, frame_mime in it.get("frames", []):
            if frame_budget <= 0:
                break
            contents.append(types.Part.from_bytes(data=frame_bytes, mime_type=frame_mime))
            frame_budget -= 1

    extracted = await genai_manager.generate_structured(
        contents=contents,
        response_schema=MultimodalExtractionResult,
        temperature=0.2,
    )

    if extracted is not None:
        args = {
            "moment_title": extracted.moment_title,
            "location_name": extracted.location_search_query,
            "spatial_significance": extracted.spatial_significance,
            "captured_date": extracted.captured_date_hint,
            "companions": extracted.companions,
            "core_life_lesson": extracted.core_life_lesson,
            "core_values": extracted.core_values,
            "observed_lexical_quirks": extracted.observed_lexical_quirks,
            "standout_style_quote": extracted.standout_style_quote,
            "lock_type": "NONE",
        }
        transcript_final = extracted.verbatim_transcript or user_transcript
    else:
        args = {
            "moment_title": "Recorded Voice Memory",
            "location_name": "Singapore",
            "spatial_significance": "Shared during live voice reflection.",
            "captured_date": first_exif.get("captured_date"),
            "companions": [],
            "core_life_lesson": user_transcript[:180] or "Preserved personal moment.",
            "core_values": ["memory"],
            "lock_type": "NONE",
        }
        transcript_final = user_transcript or "Preserved moment from live session."

    return await _persist_interview_memory(
        vault_id=vault_id,
        args=args,
        verbatim_transcript=transcript_final,
        attached_media=attached_media,
    )


async def _persist_interview_memory(
    vault_id: str,
    args: dict,
    verbatim_transcript: str,
    attached_media: list[dict],
) -> tuple[MemoryNode, list[dict]]:
    first_exif = next((it["exif"] for it in attached_media if it.get("exif")), {})
    location_name = str(args.get("location_name") or "Singapore").strip()
    spatial_sig = str(
        args.get("spatial_significance") or "Meaningful place from spoken reflection."
    ).strip()
    place = await spatial_service.resolve_place(
        location_search_query=location_name,
        spatial_significance=spatial_sig,
        exif_meta=first_exif,
    )

    captured_date = (
        str(args.get("captured_date") or "").strip()
        or first_exif.get("captured_date")
        or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )
    decade = _infer_decade(captured_date)
    companions = [str(c) for c in (args.get("companions") or []) if c]
    title = str(args.get("moment_title") or f"Memory at {place.name}").strip()
    lesson = str(args.get("core_life_lesson") or "").strip()
    values = [str(v) for v in (args.get("core_values") or []) if v]
    transcript = verbatim_transcript or lesson

    raw_lock_type = str(args.get("lock_type") or "NONE").upper()
    if raw_lock_type not in ("NONE", "HARD_AGE", "HARD_MANUAL", "SOFT_INTENT"):
        raw_lock_type = "NONE"

    lock = MilestoneLock(
        lock_type=raw_lock_type,  # type: ignore[arg-type]
        unlock_age=int(args["unlock_age"]) if args.get("unlock_age") else None,
        milestone_label=args.get("milestone_label"),
        soft_intent_tag=args.get("soft_intent_tag"),
        topic_hint=title[:40] if raw_lock_type != "NONE" else None,
        is_manually_unlocked=False,
    )

    media_models: list[MediaItem] = []
    resolved_media: list[dict] = []
    for it in attached_media:
        uri = str(it.get("uri") or "")
        if not uri:
            continue
        mtype = "video" if (it.get("media_type") == "video" or is_video_uri_or_mime(uri)) else "image"
        media_models.append(MediaItem(uri=uri, media_type=mtype))  # type: ignore[arg-type]
        signed_url = await storage_service.resolve_signed_url(uri)
        resolved_media.append({"uri": uri, "url": signed_url, "media_type": mtype})

    primary_uri = media_models[0].uri if media_models else ""
    primary_mtype = media_models[0].media_type if media_models else "image"

    companions_str = ", ".join(companions) if companions else "Solo"
    milestone_part = f" | Milestone: {lock.milestone_label}" if lock.milestone_label else ""
    summary = (
        f"[Date: {captured_date} | Era: {decade} | Place: {place.name} | With: {companions_str}{milestone_part}] "
        f"Title: {title}. Reflection: {transcript}. Lesson: {lesson}"
    )

    emb = await genai_manager.embed_text(summary, task_type="RETRIEVAL_DOCUMENT")
    meta_emb: list[float] = []
    if lock.lock_type != "NONE":
        meta_text = f"{lock.milestone_label or ''} {lock.topic_hint or ''} {lock.soft_intent_tag or ''}".strip()
        meta_emb = await genai_manager.embed_text(meta_text, task_type="RETRIEVAL_DOCUMENT")

    node = MemoryNode(
        memory_id=f"mem_{uuid.uuid4().hex[:8]}",
        vault_id=vault_id,
        created_at=datetime.now(timezone.utc),
        chronological_decade=decade,
        place=place,
        moment=MomentStream(
            photo_uri=primary_uri,
            media_type=primary_mtype,  # type: ignore[arg-type]
            media_items=media_models,
            title=title,
            captured_date=captured_date,
            companions=companions,
        ),
        mindset=MindsetStream(
            verbatim_transcript=transcript,
            core_life_lesson=lesson,
            core_values=values,
        ),
        milestone_lock=lock,
        embedding_summary=summary,
        embedding=emb,
    )
    await repository.save_memory(node, locked_metadata_embedding=meta_emb)

    # Update creator's rolling verbatim style samples & quirks cleanly
    vault = await repository.get_vault(vault_id)
    if vault:
        quote = str(args.get("standout_style_quote") or transcript[:200]).strip()
        if quote:
            samples = [s for s in vault.speaking_style.verbatim_few_shot_samples if s != quote]
            samples.insert(0, quote)
            vault.speaking_style.verbatim_few_shot_samples = samples[:6]
        quirks = args.get("observed_lexical_quirks") or []
        if quirks:
            vault.speaking_style.lexical_quirks = list(
                dict.fromkeys(vault.speaking_style.lexical_quirks + [str(q) for q in quirks])
            )[:10]
        await repository.save_vault(vault)

    return node, resolved_media


def _build_vault_live_tools() -> list[types.Tool]:
    return [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="recall_memory",
                    description=(
                        "Searches the creator's real recorded memory vault for memories matching "
                        "what the listener just asked about. ALWAYS call this tool before answering "
                        "any question about a memory, place, person, advice, or life story — never "
                        "invent or guess memories."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "query": types.Schema(
                                type=types.Type.STRING,
                                description="Natural-language search query describing what the listener asked about.",
                            )
                        },
                        required=["query"],
                    ),
                )
            ]
        )
    ]


@router.websocket("/vaults/{vault_id}/live/vault")
async def vault_live_session(
    websocket: WebSocket,
    vault_id: str,
    recipient_age_override: int | None = None,
) -> None:
    """
    Bidirectional Gemini Live Native Audio WebSocket for Mode B (Descendant Vault).
    - Hands-free continuous voice conversation with instant barge-in interruption.
    - Uses `recall_memory` tool calling backed by the deterministic gatekeeper & vector RAG
      so every memory recalled is grounded and immediately surfaces matching photos/videos
      on the translucent canvas.
    """
    await websocket.accept()

    vault = await repository.get_vault(vault_id)
    if vault is None:
        await websocket.send_json({"type": "error", "detail": f"Vault '{vault_id}' not found."})
        await websocket.close(code=1008)
        return

    if not settings.has_live_gemini_key:
        await websocket.send_json(
            {"type": "error", "detail": "GEMINI_API_KEY is required for Gemini Live voice sessions."}
        )
        await websocket.close(code=1011)
        return

    recipient_age = compute_recipient_age(vault.recipient_dob, recipient_age_override)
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

    system_instruction = f"""You are preserving and speaking in first person as {vault.creator_name}, having a warm, natural live voice conversation with {audience_desc}.

CRITICAL GROUNDING RULES:
1. Whenever the listener asks about ANY memory, place, person, experience, advice, or moment, you MUST call `recall_memory` FIRST before answering.
2. Speak strictly from what `recall_memory` returns (and any photo/video frames attached with it). NEVER invent people, dates, places, or stories that were not returned by `recall_memory`.
3. Follow the `mode` returned by `recall_memory`:
   - `EXACT_GROUNDED`: Open by grounding where you were (e.g., "I was at..."), weave in a brief natural visual detail if visible in the attached photo/video, and share the stored experience warmly.
   - `BOUNDARY_PIVOT`: Warmly and honestly say you didn't record that topic (zero fabrication), then naturally pivot to the closest real memory returned.
   - `LOCKED_TEASER`: Warmly tell the listener you recorded a sealed time-capsule for that milestone (mentioning its label or unlock age), gently tease them not to peek early, and NEVER guess secret details.
4. Keep each spoken turn natural and conversational (2–4 sentences unless the listener asks you to go deeper), so the live conversation flows effortlessly.

SPEAKING STYLE FINGERPRINT:
- Cadence: {style.cadence_pattern} (~{style.pace_wpm} WPM)
- Natural lexical quirks (use organically, never caricature): {quirks}
- Forbidden AI cliches (NEVER use these words): {forbidden}
- Verbatim voice samples from {vault.creator_name}:
{few_shots}"""

    live_client = genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1beta"},
    )
    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_instruction,
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede")
            )
        ),
        tools=_build_vault_live_tools(),
    )

    try:
        async with live_client.aio.live.connect(
            model=settings.gemini_live_model,
            config=live_config,
        ) as session:
            await websocket.send_json(
                {"type": "ready", "model": settings.gemini_live_model}
            )

            await session.send_client_content(
                turns=types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text="I just opened your memory vault. Greet me briefly and warmly in one short sentence."
                        )
                    ],
                ),
                turn_complete=True,
            )

            async def _browser_to_gemini() -> None:
                while True:
                    msg = await websocket.receive()
                    if msg.get("type") == "websocket.disconnect":
                        break

                    if msg.get("bytes"):
                        chunk_bytes: bytes = msg["bytes"]
                        await session.send_realtime_input(
                            audio=types.Blob(
                                data=chunk_bytes,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                    elif msg.get("text"):
                        payload = json.loads(msg["text"])
                        msg_type = payload.get("type")

                        if msg_type in ("end", "finish"):
                            await websocket.send_json({"type": "session_ended"})
                            break

                        if msg_type == "text_query":
                            q_text = str(payload.get("text") or "").strip()
                            if q_text:
                                await session.send_client_content(
                                    turns=types.Content(
                                        role="user",
                                        parts=[types.Part.from_text(text=q_text)],
                                    ),
                                    turn_complete=True,
                                )

            async def _handle_recall_memory(query: str) -> dict:
                detected_intents = detect_soft_intents(query)
                query_embedding = await genai_manager.embed_text(
                    query, task_type="RETRIEVAL_QUERY"
                )
                unlocked_hits, locked_hits = await run_gatekeeper_dual_retrieval(
                    repository=repository,
                    vault_id=vault_id,
                    query_embedding=query_embedding,
                    recipient_age=recipient_age,
                    detected_soft_intents=detected_intents,
                    top_k=3,
                )
                mode, active_candidates, locked_meta = determine_grounding_state(
                    unlocked_hits, locked_hits
                )

                if mode == "LOCKED_TEASER" and locked_meta is not None:
                    await websocket.send_json(
                        {
                            "type": "memory_surface",
                            "mode": mode,
                            "media_urls": [],
                            "memory_title": locked_meta.milestone_label or "Sealed Time Capsule",
                            "place_name": "",
                        }
                    )
                    return {
                        "mode": "LOCKED_TEASER",
                        "locked_capsule": locked_meta.model_dump(),
                        "instruction": (
                            "A sealed milestone capsule matched this question. Warmly tell the listener "
                            "you recorded a special capsule for this milestone, gently tease them not to "
                            "peek early, and never invent secret details."
                        ),
                    }

                gallery_urls: list[str] = []
                primary_title = ""
                primary_place = ""

                if active_candidates:
                    primary_node = active_candidates[0][0]
                    primary_title = primary_node.moment.title
                    primary_place = primary_node.place.name

                    uris_to_resolve: list[tuple[str, str]] = []
                    if primary_node.moment.media_items:
                        for item in primary_node.moment.media_items:
                            if item.uri:
                                uris_to_resolve.append((item.uri, item.media_type))
                    elif primary_node.moment.photo_uri:
                        uris_to_resolve.append(
                            (primary_node.moment.photo_uri, primary_node.moment.media_type)
                        )

                    for node, _ in active_candidates[1:]:
                        if node.moment.photo_uri:
                            uris_to_resolve.append((node.moment.photo_uri, node.moment.media_type))

                    if uris_to_resolve:
                        resolved = await asyncio.gather(
                            *[storage_service.resolve_signed_url(u) for u, _ in uris_to_resolve]
                        )
                        gallery_urls = list(dict.fromkeys(u for u in resolved if u))

                    # Immediately surface matching photos/videos on the translucent canvas
                    if gallery_urls:
                        await websocket.send_json(
                            {
                                "type": "memory_surface",
                                "mode": mode,
                                "media_urls": gallery_urls,
                                "memory_title": primary_title,
                                "place_name": primary_place,
                            }
                        )

                    # Feed up to 2 visual frames from the primary memory into the Live session
                    frame_budget = 2
                    primary_media_uris: list[tuple[str, str]] = []
                    if primary_node.moment.media_items:
                        primary_media_uris = [
                            (it.uri, it.media_type)
                            for it in primary_node.moment.media_items
                            if it.uri
                        ]
                    elif primary_node.moment.photo_uri:
                        primary_media_uris = [
                            (primary_node.moment.photo_uri, primary_node.moment.media_type)
                        ]

                    for uri, mtype in primary_media_uris:
                        if frame_budget <= 0:
                            break
                        loaded = await storage_service.read_bytes(uri)
                        if loaded is None:
                            continue
                        raw_bytes, mime = loaded
                        if mtype == "video" or is_video_uri_or_mime(uri, mime):
                            frames = await extract_video_keyframes(raw_bytes, uri, max_frames=1)
                            for fb in frames:
                                await session.send_realtime_input(
                                    media=types.Blob(data=fb, mime_type="image/jpeg")
                                )
                                frame_budget -= 1
                        else:
                            await session.send_realtime_input(
                                media=types.Blob(data=raw_bytes, mime_type=mime)
                            )
                            frame_budget -= 1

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
                    for n, _ in active_candidates
                ]

                if mode == "BOUNDARY_PIVOT":
                    instruction = (
                        "The listener asked about something outside your recorded memories. "
                        "Warmly and honestly say you didn't record that (zero fabrication), "
                        "then naturally pivot to the closest real memory provided."
                    )
                else:
                    instruction = (
                        "Answer strictly from these recorded memories and any attached photo/video frames. "
                        "Ground where you were, briefly mention a real visual detail if visible, "
                        "and share the experience warmly in your speaking style."
                    )

                return {
                    "mode": mode,
                    "memories": serialized_nodes,
                    "instruction": instruction,
                }

            async def _gemini_to_browser() -> None:
                while True:
                    async for response in session.receive():
                        server_content = getattr(response, "server_content", None)
                        if server_content is not None:
                            if getattr(server_content, "interrupted", False):
                                await websocket.send_json({"type": "interrupted"})

                            in_tx = getattr(server_content, "input_transcription", None)
                            if in_tx and getattr(in_tx, "text", None):
                                await websocket.send_json(
                                    {"type": "transcript", "role": "user", "text": in_tx.text}
                                )

                            out_tx = getattr(server_content, "output_transcription", None)
                            if out_tx and getattr(out_tx, "text", None):
                                await websocket.send_json(
                                    {
                                        "type": "transcript",
                                        "role": "assistant",
                                        "text": out_tx.text,
                                    }
                                )

                            model_turn = getattr(server_content, "model_turn", None)
                            if model_turn and getattr(model_turn, "parts", None):
                                for part in model_turn.parts:
                                    inline = getattr(part, "inline_data", None)
                                    if inline and getattr(inline, "data", None):
                                        await websocket.send_json(
                                            {
                                                "type": "audio",
                                                "data_base64": base64.b64encode(
                                                    inline.data
                                                ).decode("ascii"),
                                                "sample_rate": 24000,
                                            }
                                        )

                        tool_call = getattr(response, "tool_call", None)
                        if tool_call and getattr(tool_call, "function_calls", None):
                            func_responses: list[types.FunctionResponse] = []
                            for fc in tool_call.function_calls:
                                args = dict(fc.args or {})
                                if fc.name == "recall_memory":
                                    q = str(args.get("query") or "").strip()
                                    result = await _handle_recall_memory(
                                        q or "Tell me about one of your memories"
                                    )
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc.name,
                                            response=result,
                                        )
                                    )
                            if func_responses:
                                await session.send_tool_response(
                                    function_responses=func_responses
                                )

            t_in = asyncio.create_task(_browser_to_gemini())
            t_out = asyncio.create_task(_gemini_to_browser())
            done, pending = await asyncio.wait(
                {t_in, t_out}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            for task in done:
                exc = task.exception()
                if exc and not isinstance(exc, WebSocketDisconnect):
                    logger.warning("Vault Gemini Live task ended with error: %s", exc)

    except WebSocketDisconnect:
        logger.info("Vault Live session disconnected for vault '%s'", vault_id)
    except Exception as exc:
        logger.exception("Vault Gemini Live session error: %s", exc)
        try:
            await websocket.send_json({"type": "error", "detail": str(exc)})
        except Exception:
            pass
