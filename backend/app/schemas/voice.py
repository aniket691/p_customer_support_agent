"""Schemas for the voice transcription fallback."""

from pydantic import BaseModel


class TranscriptionOut(BaseModel):
    """Transcript returned to the voice UI."""

    text: str
    model: str
