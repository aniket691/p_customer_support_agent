"""Server-side speech-to-text fallback for voice mode.

Chrome's built-in recognizer streams audio to a vendor speech service, which
can be unreachable on restricted networks or behind a TLS-inspecting proxy.
When that happens the frontend uploads the short recording here instead.

Audio is transcribed with Groq Whisper using the same API key and CA bundle as
the chat model. It is processed in memory and never persisted.
"""

from __future__ import annotations

import logging

from app.core.config import Settings

logger = logging.getLogger(__name__)

_CONTENT_TYPE_SUFFIXES = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/m4a": ".m4a",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
}

_KNOWN_SUFFIXES = (".webm", ".ogg", ".wav", ".mp3", ".m4a", ".mp4", ".flac")


class TranscriptionError(RuntimeError):
    """Raised when a recording cannot be transcribed."""


def _suffix_for(filename: str, content_type: str | None) -> str:
    """Pick a file suffix Groq recognises, preferring the declared MIME type."""
    normalized = (content_type or "").split(";")[0].strip().lower()
    if normalized in _CONTENT_TYPE_SUFFIXES:
        return _CONTENT_TYPE_SUFFIXES[normalized]
    lowered = filename.lower()
    for suffix in _KNOWN_SUFFIXES:
        if lowered.endswith(suffix):
            return suffix
    return ".webm"


class TranscriptionService:
    """Transcribe one short voice clip with Groq Whisper."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def transcribe(self, *, audio: bytes, filename: str, content_type: str | None) -> str:
        if not audio:
            raise TranscriptionError("The recording was empty.")
        if len(audio) > self._settings.voice_max_audio_bytes:
            raise TranscriptionError("The recording is too long. Try a shorter question.")

        from groq import AsyncGroq

        try:
            api_key = self._settings.require_groq_key()
        except RuntimeError as exc:
            raise TranscriptionError(
                "Voice transcription is not configured on this server."
            ) from exc

        http_client = None
        if self._settings.llm_ca_bundle:
            import httpx

            http_client = httpx.AsyncClient(verify=self._settings.llm_ca_bundle, timeout=60.0)

        suffix = _suffix_for(filename, content_type)
        upload_name = filename if filename.lower().endswith(suffix) else f"recording{suffix}"
        try:
            client = AsyncGroq(
                api_key=api_key,
                timeout=60.0,
                max_retries=1,
                http_client=http_client,
            )
            response = await client.audio.transcriptions.create(
                file=(upload_name, audio, content_type or "application/octet-stream"),
                model=self._settings.llm_transcription_model,
                response_format="json",
            )
        except Exception as exc:
            logger.warning("Groq transcription failed: %s", exc)
            raise TranscriptionError("Speech transcription failed. Please try again.") from exc
        finally:
            if http_client is not None:
                await http_client.aclose()

        return (getattr(response, "text", "") or "").strip()
