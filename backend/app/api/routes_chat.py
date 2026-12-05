from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.schemas.llm_outputs import ChatStreamRequest
from app.services.rag_engine import stream_grounded_conversation
from app.services.repository import repository

router = APIRouter(prefix="/api/v1", tags=["chat"])


@router.post("/vaults/{vault_id}/chat/stream")
async def chat_stream(vault_id: str, request: Request) -> StreamingResponse:
    vault = await repository.get_vault(vault_id)
    if vault is None:
        raise HTTPException(status_code=404, detail=f"Vault '{vault_id}' not found.")

    content_type = (request.headers.get("content-type") or "").lower()
    query_text: str | None = None
    query_audio_bytes: bytes | None = None
    query_audio_filename = "query.webm"
    recipient_age_override: int | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        raw_q = form.get("query_text")
        if isinstance(raw_q, str):
            query_text = raw_q
        raw_age = form.get("recipient_age_override")
        if isinstance(raw_age, str) and raw_age.strip():
            recipient_age_override = int(raw_age.strip())
        audio_upload = form.get("query_audio")
        if audio_upload is not None and hasattr(audio_upload, "read"):
            query_audio_bytes = await audio_upload.read()
            query_audio_filename = getattr(audio_upload, "filename", None) or "query.webm"
    else:
        body = await request.json()
        parsed = ChatStreamRequest.model_validate(body)
        query_text = parsed.query_text
        recipient_age_override = parsed.recipient_age_override

    event_generator = stream_grounded_conversation(
        repository=repository,
        vault=vault,
        query_text=query_text,
        query_audio_bytes=query_audio_bytes,
        query_audio_filename=query_audio_filename,
        recipient_age_override=recipient_age_override,
    )

    return StreamingResponse(
        event_generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
