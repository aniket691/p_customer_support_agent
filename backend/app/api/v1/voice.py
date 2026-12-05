"""Authenticated voice transcription endpoints.

The browser recognizer is the fast path, but it depends on a vendor service
that may be unreachable. These endpoints accept a short recording from the
signed-in customer or staff member and return text, so voice mode keeps
working without exposing an unauthenticated audio API.

Both routes enforce the same tenant boundaries as the chat endpoints:
customer tokens are scoped to one organization, staff tokens must belong to a
member of the organization in the path.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from app.core.config import Settings, get_settings
from app.core.dependencies import (
    CustomerContext,
    OrgContext,
    get_customer_context,
    get_org_context_by_slug,
)
from app.core.exceptions import AppError
from app.schemas.voice import TranscriptionOut
from app.services.transcription_service import TranscriptionError, TranscriptionService

support_voice_router = APIRouter(prefix="/support/{org_slug}/voice", tags=["voice"])
portal_voice_router = APIRouter(prefix="/portal/{org_slug}/voice", tags=["voice"])


async def _transcribe_upload(file: UploadFile, settings: Settings) -> TranscriptionOut:
    limit = settings.voice_max_audio_bytes
    # Read at most one byte past the limit so an oversized upload is rejected
    # without buffering the whole body.
    audio = await file.read(limit + 1)
    if not audio:
        raise AppError(
            code="VOICE_AUDIO_EMPTY",
            message="No audio was uploaded.",
            status_code=422,
        )
    if len(audio) > limit:
        raise AppError(
            code="VOICE_AUDIO_TOO_LARGE",
            message="That recording is too large. Ask a shorter question.",
            status_code=413,
        )

    try:
        text = await TranscriptionService(settings).transcribe(
            audio=audio,
            filename=file.filename or "recording.webm",
            content_type=file.content_type,
        )
    except TranscriptionError as exc:
        raise AppError(
            code="VOICE_TRANSCRIPTION_FAILED",
            message=str(exc),
            status_code=502,
        ) from exc

    if not text.strip():
        raise AppError(
            code="VOICE_NO_SPEECH",
            message="I didn't catch any speech. Please try again.",
            status_code=422,
        )

    return TranscriptionOut(text=text.strip(), model=settings.llm_transcription_model)


@support_voice_router.post("/transcribe", response_model=TranscriptionOut)
async def transcribe_customer_voice(
    file: UploadFile = File(...),
    _ctx: CustomerContext = Depends(get_customer_context),
    settings: Settings = Depends(get_settings),
) -> TranscriptionOut:
    """Transcribe a customer recording for the AI assistant."""
    return await _transcribe_upload(file, settings)


@portal_voice_router.post("/transcribe", response_model=TranscriptionOut)
async def transcribe_portal_voice(
    file: UploadFile = File(...),
    _ctx: OrgContext = Depends(get_org_context_by_slug),
    settings: Settings = Depends(get_settings),
) -> TranscriptionOut:
    """Transcribe a staff recording for the AI assistant."""
    return await _transcribe_upload(file, settings)
