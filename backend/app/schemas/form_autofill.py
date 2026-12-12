"""Schemas for form autofill profiles and suggestions.

The extension only sends field metadata (labels, names, types), never the
values a user has typed. Suggestions are therefore computed server-side from
tenant data the caller is already authorized to read.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_MAX_FIELDS = 100
_MAX_KEY = 120
_MAX_VALUE = 2000
_MAX_MAPPINGS = 200


def _clean_mappings(mappings: dict[str, str] | None) -> dict[str, str] | None:
    if mappings is None:
        return None
    if len(mappings) > _MAX_MAPPINGS:
        raise ValueError(f"At most {_MAX_MAPPINGS} field mappings are allowed.")
    cleaned: dict[str, str] = {}
    for key, value in mappings.items():
        if not key.strip() or len(key) > _MAX_KEY:
            raise ValueError("Field mapping keys must be non-empty and at most 120 chars.")
        if len(value) > _MAX_VALUE:
            raise ValueError("Field mapping values must be at most 2000 chars.")
        cleaned[key.strip()] = value
    return cleaned


class FormFieldIn(BaseModel):
    """Metadata for one form control observed by the extension."""

    key: str = Field(..., min_length=1, max_length=_MAX_KEY)
    name: str | None = Field(default=None, max_length=_MAX_KEY)
    field_id: str | None = Field(default=None, max_length=_MAX_KEY)
    label: str | None = Field(default=None, max_length=250)
    placeholder: str | None = Field(default=None, max_length=250)
    field_type: str | None = Field(default=None, max_length=40)
    autocomplete: str | None = Field(default=None, max_length=80)
    tag: str | None = Field(default=None, max_length=20)
    options: list[str] = Field(default_factory=list, max_length=50)
    contenteditable: bool = False

    @field_validator("options")
    @classmethod
    def trim_options(cls, values: list[str]) -> list[str]:
        return [value[:120] for value in values[:50]]


class AutofillSuggestRequest(BaseModel):
    """Observed form schema plus optional ticket context."""

    domain: str = Field(..., min_length=1, max_length=255)
    page_url: str | None = Field(default=None, max_length=2048)
    fields: list[FormFieldIn] = Field(..., min_length=1, max_length=_MAX_FIELDS)
    conversation_id: UUID | None = None
    customer_id: UUID | None = None


class AutofillSuggestion(BaseModel):
    """Proposed value for one field key."""

    key: str
    value: str
    source: str
    confidence: float = Field(ge=0.0, le=1.0)


class AutofillSuggestResponse(BaseModel):
    """Deterministic suggestions plus keys that could not be mapped."""

    profile_id: UUID | None = None
    suggestions: list[AutofillSuggestion] = Field(default_factory=list)
    unmapped: list[str] = Field(default_factory=list)


class FormProfileCreate(BaseModel):
    """Create or replace the mapping profile for one domain."""

    name: str = Field(..., min_length=1, max_length=120)
    domain: str = Field(..., min_length=1, max_length=255)
    field_mappings: dict[str, str] = Field(default_factory=dict)
    is_active: bool = True

    @field_validator("field_mappings")
    @classmethod
    def validate_mappings(cls, mappings: dict[str, str]) -> dict[str, str]:
        return _clean_mappings(mappings) or {}


class FormProfileUpdate(BaseModel):
    """Partial update of a form profile."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    field_mappings: dict[str, str] | None = None
    is_active: bool | None = None

    @field_validator("field_mappings")
    @classmethod
    def validate_mappings(cls, mappings: dict[str, str] | None) -> dict[str, str] | None:
        return _clean_mappings(mappings)


class FormProfileOut(BaseModel):
    """Tenant-scoped form profile."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    domain: str
    field_mappings: dict[str, Any]
    is_active: bool
    created_by: UUID | None = None
    created_at: datetime
    updated_at: datetime
