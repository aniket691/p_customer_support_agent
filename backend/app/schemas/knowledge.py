"""Schemas for the knowledge base and RAG search API."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentCreate(BaseModel):
    """Manual text ingestion payload."""

    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=1, max_length=2_000_000)
    source_type: str = Field(default="manual", pattern=r"^(manual|url)$")

    @field_validator("title", "content")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class DocumentOut(BaseModel):
    """Knowledge document summary."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    title: str
    source_type: str
    file_name: str | None = None
    mime_type: str | None = None
    file_size_bytes: int | None = None
    status: str
    error_message: str | None = None
    chunk_count: int
    uploaded_by: UUID | None = None
    created_at: datetime
    updated_at: datetime


class DocumentListOut(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)

    @field_validator("query")
    @classmethod
    def strip_query(cls, value: str) -> str:
        return value.strip()


class KnowledgeSearchResult(BaseModel):
    document_id: str
    title: str
    chunk_id: str
    content: str
    snippet: str
    score: float


class KnowledgeSearchOut(BaseModel):
    results: list[KnowledgeSearchResult]
