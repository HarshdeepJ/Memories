from datetime import datetime
import re
import uuid
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response

from app.config import settings

from app.schemas.memory_node import MaskedMemorySummary, ResolvedMediaItem
from app.schemas.vault import CreateVaultRequest, VaultProfile
from app.schemas.voice import VoiceEnrollmentResult
from app.services.demo_seeder import seed_singapore_demo_vault
from app.services.gatekeeper import compute_recipient_age
from app.services.media_processor import is_video_uri_or_mime
from app.services.repository import repository
from app.services.storage_service import storage_service
from app.services.voice_adapter import voice_orchestrator

router = APIRouter(prefix="/api/v1", tags=["vaults"])


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    return slug or f"vault_{uuid.uuid4().hex[:8]}"


async def _build_vault_response(
    vault: VaultProfile, recipient_age_override: int | None = None
) -> dict:
    effective_age = compute_recipient_age(vault.recipient_dob, recipient_age_override)
    masked_tuples = await repository.list_memories_masked(vault.vault_id, effective_age)

    summaries: list[MaskedMemorySummary] = []
    for is_locked, node, lock, created_iso, decade in masked_tuples:
        created_dt = (
            datetime.fromisoformat(created_iso)
            if created_iso
            else datetime.now()
        )
        if not is_locked and node is not None:
            raw_items = node.moment.media_items or (
                [
                    type(
                        "_Item",
                        (),
                        {
                            "uri": node.moment.photo_uri,
                            "media_type": "video"
                            if (
                                node.moment.media_type == "video"
                                or is_video_uri_or_mime(node.moment.photo_uri)
                            )
                            else "image",
                        },
                    )()
                ]
                if node.moment.photo_uri
                else []
            )
            resolved_items: list[ResolvedMediaItem] = []
            for it in raw_items:
                if not it.uri:
                    continue
                url = await storage_service.resolve_signed_url(it.uri)
                mtype = (
                    "video"
                    if (it.media_type == "video" or is_video_uri_or_mime(it.uri))
                    else "image"
                )
                resolved_items.append(ResolvedMediaItem(url=url, media_type=mtype))

            signed_photo = resolved_items[0].url if resolved_items else ""
            primary_mtype = resolved_items[0].media_type if resolved_items else "image"
            summaries.append(
                MaskedMemorySummary(
                    memory_id=node.memory_id,
                    vault_id=vault.vault_id,
                    created_at=node.created_at,
                    chronological_decade=node.chronological_decade,
                    is_locked=False,
                    milestone_lock=node.milestone_lock,
                    title=node.moment.title,
                    captured_date=node.moment.captured_date,
                    photo_url=signed_photo,
                    media_type=primary_mtype,
                    media_items=resolved_items,
                    place=node.place,
                    companions=node.moment.companions,
                    core_life_lesson=node.mindset.core_life_lesson,
                    core_values=node.mindset.core_values,
                    verbatim_transcript=node.mindset.verbatim_transcript,
                )
            )
        else:
            summaries.append(
                MaskedMemorySummary(
                    memory_id=lock.milestone_label or f"locked_{len(summaries)}",
                    vault_id=vault.vault_id,
                    created_at=created_dt,
                    chronological_decade=decade,
                    is_locked=True,
                    milestone_lock=lock,
                )
            )

    # Ensure locked summaries retain exact memory_id from headers so UI can unlock HARD_MANUAL capsules
    if hasattr(repository, "_load_headers_sync"):
        hdrs = repository._load_headers_sync(vault.vault_id)  # noqa: SLF001
        # Match locked items cleanly in order
        locked_ids_by_label: dict[tuple, list[str]] = {}
        for mid, h in hdrs.items():
            lk = h.get("milestone_lock", {})
            key = (lk.get("lock_type"), lk.get("milestone_label"), h.get("created_at"))
            locked_ids_by_label.setdefault(key, []).append(mid)
        for s in summaries:
            if s.is_locked:
                key = (
                    s.milestone_lock.lock_type,
                    s.milestone_lock.milestone_label,
                    s.created_at.isoformat(),
                )
                candidates = locked_ids_by_label.get(key) or []
                if candidates:
                    s.memory_id = candidates.pop(0)

    return {
        "vault": vault.model_dump(mode="json"),
        "computed_recipient_age": effective_age,
        "memories": [m.model_dump(mode="json") for m in summaries],
    }


@router.post("/vaults")
async def create_vault(req: CreateVaultRequest) -> dict:
    vault_id = (
        _slugify(req.vault_id)
        if req.vault_id
        else f"{_slugify(req.creator_name)}_{uuid.uuid4().hex[:6]}"
    )
    vault = VaultProfile(
        vault_id=vault_id,
        creator_name=req.creator_name.strip(),
        recipient_name=req.recipient_name.strip(),
        recipient_dob=req.recipient_dob,
    )
    await repository.save_vault(vault)
    return await _build_vault_response(vault)


@router.get("/vaults")
async def list_vaults() -> dict:
    vaults = await repository.list_vaults()
    return {"vaults": [v.model_dump(mode="json") for v in vaults]}


@router.get("/vaults/{vault_id}")
async def get_vault(
    vault_id: str,
    recipient_age_override: int | None = Query(default=None, ge=0, le=120),
) -> dict:
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")
    return await _build_vault_response(vault, recipient_age_override)


@router.post("/vaults/{vault_id}/voice/enroll", response_model=VoiceEnrollmentResult)
async def enroll_voice(
    vault_id: str,
    consent_audio: UploadFile = File(...),
    source_audio: UploadFile | None = File(default=None),
) -> VoiceEnrollmentResult:
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")

    consent_bytes = await consent_audio.read()
    source_bytes = b""
    source_filename = "source.wav"
    if source_audio is not None:
        source_bytes = await source_audio.read()
        source_filename = source_audio.filename or "source.webm"
    elif vault.voice_profile.source_audio_uri:
        loaded = await storage_service.read_bytes(vault.voice_profile.source_audio_uri)
        if loaded is not None:
            source_bytes = loaded[0]
            source_filename = "captured_creator_voice.wav"

    if not source_bytes:
        raise HTTPException(
            status_code=400,
            detail="Please record your natural voice sample first (or speak in Creator Mode).",
        )

    updated_vault, enrollment_result = await voice_orchestrator.verify_and_enroll_voice(
        vault=vault,
        source_raw_bytes=source_bytes,
        source_filename=source_filename,
        consent_raw_bytes=consent_bytes,
        consent_filename=consent_audio.filename or "consent.webm",
    )
    await repository.save_vault(updated_vault)
    return enrollment_result


@router.post("/vaults/{vault_id}/memories/{memory_id}/unlock")
async def unlock_memory_capsule(vault_id: str, memory_id: str) -> dict:
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")

    unlocked_node = await repository.unlock_memory_capsule(vault_id, memory_id)
    if unlocked_node is None:
        raise HTTPException(
            status_code=404,
            detail=f"Memory capsule '{memory_id}' not found in vault '{vault_id}'.",
        )
    signed_photo = await storage_service.resolve_signed_url(unlocked_node.moment.photo_uri)
    summary = MaskedMemorySummary(
        memory_id=unlocked_node.memory_id,
        vault_id=vault_id,
        created_at=unlocked_node.created_at,
        chronological_decade=unlocked_node.chronological_decade,
        is_locked=False,
        milestone_lock=unlocked_node.milestone_lock,
        title=unlocked_node.moment.title,
        captured_date=unlocked_node.moment.captured_date,
        photo_url=signed_photo,
        place=unlocked_node.place,
        companions=unlocked_node.moment.companions,
        core_life_lesson=unlocked_node.mindset.core_life_lesson,
        core_values=unlocked_node.mindset.core_values,
        verbatim_transcript=unlocked_node.mindset.verbatim_transcript,
    )
    return {
        "status": "UNLOCKED",
        "memory": summary.model_dump(mode="json"),
    }


@router.post("/vaults/{vault_id}/media/upload")
async def upload_vault_media(
    vault_id: str,
    file: UploadFile = File(...),
) -> dict:
    """Uploads an image or video clip cleanly over HTTP multipart (avoiding WS size limits)."""
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded media file is empty.")

    filename = file.filename or "artifact.jpg"
    mime_type = file.content_type or "application/octet-stream"
    is_vid = is_video_uri_or_mime(filename, mime_type)
    category = "videos" if is_vid else "photos"

    media_uri = await storage_service.upload_bytes(
        vault_id, category, filename, raw_bytes, mime_type
    )
    signed_url = await storage_service.resolve_signed_url(media_uri)
    return {
        "media_uri": media_uri,
        "media_url": signed_url,
        "media_type": "video" if is_vid else "image",
        "mime_type": mime_type,
        "filename": filename,
    }


@router.get("/media/{object_path:path}")
async def serve_vault_media(object_path: str) -> Response:
    """Fallback media streaming proxy for Cloud Run when GCS V4 SignBlob IAM isn't configured."""
    clean_path = object_path.lstrip("/")
    if ".." in clean_path:
        raise HTTPException(status_code=400, detail="Invalid media path.")

    uri = (
        f"local://{clean_path}"
        if settings.use_local_store
        else f"gs://{settings.gcs_bucket_name}/{clean_path}"
    )
    loaded = await storage_service.read_bytes(uri)
    if loaded is None:
        raise HTTPException(status_code=404, detail="Media artifact not found.")
    data, mime = loaded
    return Response(
        content=data,
        media_type=mime,
        headers={"Cache-Control": "private, max-age=1800"},
    )


@router.post("/demo/seed")
async def seed_demo() -> dict:
    vault = await seed_singapore_demo_vault(repository)
    return await _build_vault_response(vault)
