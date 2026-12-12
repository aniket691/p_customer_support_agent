"""Tenant-scoped form autofill profiles and deterministic suggestions.

The extension never sends typed values. It sends a sanitised description of the
form controls, and this service maps them to tenant data the signed-in staff
user is already allowed to read. Sensitive controls (passwords, payment data,
OTP, government ids) are never suggested.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.conversation import Conversation, Customer
from app.models.form_profile import FormProfile
from app.models.organization import Organization
from app.models.user import User
from app.schemas.form_autofill import (
    AutofillSuggestion,
    AutofillSuggestRequest,
    AutofillSuggestResponse,
    FormFieldIn,
    FormProfileCreate,
    FormProfileUpdate,
)

_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,253}[a-z0-9])?$")
_NORMALISE_RE = re.compile(r"[^a-z0-9]+")

_SENSITIVE_WORDS = (
    "password",
    "passwd",
    "passcode",
    "otp",
    "one time",
    "cvv",
    "cvc",
    "cc number",
    "ccnumber",
    "card number",
    "cardnumber",
    "credit card",
    "creditcard",
    "security code",
    "ssn",
    "social security",
    "secret",
    "api key",
    "access token",
)

_SENSITIVE_TYPES = {
    "password",
    "hidden",
    "file",
    "submit",
    "button",
    "reset",
    "image",
    "checkbox",
    "radio",
}

_TEXT_TYPES = {"text", "email", "tel", "url", "search", "textarea", "select", "select-one"}

SUPPORTED_TOKENS = frozenset(
    {
        "organization.name",
        "organization.slug",
        "agent.name",
        "agent.email",
        "customer.id",
        "customer.name",
        "customer.first_name",
        "customer.last_name",
        "customer.email",
        "customer.external_id",
        "ticket.id",
        "ticket.subject",
        "ticket.status",
        "ticket.priority",
        "ticket.summary",
    }
)


def _validate_mapping_tokens(mappings: dict[str, str]) -> None:
    """Reject unknown tokens so typos surface at save time, not silently."""
    for token in mappings.values():
        if token.startswith("literal:"):
            continue
        if token not in SUPPORTED_TOKENS:
            raise AppError(
                code="INVALID_FIELD_MAPPING",
                message=(
                    f"Unsupported mapping token '{token}'. Use a documented token "
                    "or a literal:<text> value."
                ),
                status_code=422,
            )


def normalize_domain(value: str) -> str:
    """Return a bare lowercase host, rejecting anything that is not a hostname."""
    raw = value.strip().lower()
    if "://" in raw:
        raw = raw.split("://", 1)[1]
    raw = raw.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if "@" in raw:
        raw = raw.rsplit("@", 1)[1]
    raw = raw.split(":", 1)[0].rstrip(".")
    if not raw or not _DOMAIN_RE.fullmatch(raw):
        raise AppError(
            code="INVALID_DOMAIN",
            message="Provide a valid domain such as crm.example.com.",
            status_code=422,
        )
    return raw


def _normalise_key(value: str | None) -> str:
    if not value:
        return ""
    return _NORMALISE_RE.sub(" ", value.lower()).strip()


def _field_haystack(field: FormFieldIn) -> str:
    parts = [
        field.name,
        field.field_id,
        field.label,
        field.placeholder,
        field.autocomplete,
        field.key,
    ]
    return " ".join(part for part in (_normalise_key(item) for item in parts) if part)


def _is_sensitive(field: FormFieldIn) -> bool:
    field_type = (field.field_type or "").lower()
    if field_type in _SENSITIVE_TYPES:
        return True
    haystack = _field_haystack(field)
    return any(word in haystack for word in _SENSITIVE_WORDS)


def _supports_text(field: FormFieldIn) -> bool:
    field_type = (field.field_type or "text").lower()
    return field_type in _TEXT_TYPES or field.contenteditable


@dataclass(frozen=True)
class _Context:
    organization: Organization
    agent: User
    customer: Customer | None = None
    conversation: Conversation | None = None


def _first_last(name: str | None) -> tuple[str, str]:
    if not name:
        return "", ""
    parts = name.strip().split(None, 1)
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], parts[1]


def _token_value(token: str, context: _Context) -> tuple[str, str] | None:
    """Resolve a mapping token to (value, human source label)."""
    if token.startswith("literal:"):
        return token[len("literal:") :], "profile.literal"

    customer = context.customer
    conversation = context.conversation
    first, last = _first_last(customer.name if customer else None)

    resolvers: dict[str, tuple[str | None, str]] = {
        "organization.name": (context.organization.name, "organization.name"),
        "organization.slug": (context.organization.slug, "organization.slug"),
        "agent.name": (context.agent.full_name, "agent.name"),
        "agent.email": (context.agent.email, "agent.email"),
        "customer.id": (str(customer.id) if customer else None, "customer.id"),
        "customer.name": (customer.name if customer else None, "customer.name"),
        "customer.first_name": (first or None, "customer.name"),
        "customer.last_name": (last or None, "customer.name"),
        "customer.email": (customer.email if customer else None, "customer.email"),
        "customer.external_id": (
            customer.external_id if customer else None,
            "customer.external_id",
        ),
        "ticket.id": (str(conversation.id) if conversation else None, "ticket.id"),
        "ticket.subject": (conversation.subject if conversation else None, "ticket.subject"),
        "ticket.status": (conversation.status if conversation else None, "ticket.status"),
        "ticket.priority": (conversation.priority if conversation else None, "ticket.priority"),
        "ticket.summary": (conversation.summary if conversation else None, "ticket.summary"),
    }
    value, source = resolvers.get(token, (None, ""))
    if value is None or not str(value).strip():
        return None
    return str(value), source


def _heuristic(field: FormFieldIn, context: _Context) -> tuple[str, str, float] | None:
    """Best-effort match for common autocomplete names and labels."""
    autocomplete = _normalise_key(field.autocomplete)
    haystack = _field_haystack(field)

    exact_autocomplete = {
        "email": "customer.email",
        "given name": "customer.first_name",
        "family name": "customer.last_name",
        "name": "customer.name",
        "organization": "organization.name",
    }
    if autocomplete in exact_autocomplete:
        resolved = _token_value(exact_autocomplete[autocomplete], context)
        if resolved:
            return resolved[0], resolved[1], 0.95

    # Order matters: check organization/company before the generic "name" rule.
    ordered_rules: tuple[tuple[tuple[str, ...], str, float], ...] = (
        (("e mail", "email", "email address"), "customer.email", 0.9),
        (
            ("first name", "given name", "forename", "fname"),
            "customer.first_name",
            0.88,
        ),
        (("last name", "surname", "family name", "lname"), "customer.last_name", 0.88),
        (
            ("company", "organization", "organisation", "account name", "business name"),
            "organization.name",
            0.82,
        ),
        (("full name", "contact name", "customer name", "your name"), "customer.name", 0.85),
        (
            ("external id", "customer id", "account id", "account number"),
            "customer.external_id",
            0.8,
        ),
        (
            ("ticket id", "conversation id", "case id", "reference number", "reference id"),
            "ticket.id",
            0.85,
        ),
        (
            ("subject", "ticket subject", "case subject", "reason", "summary", "title"),
            "ticket.subject",
            0.8,
        ),
        (("priority", "severity"), "ticket.priority", 0.7),
        (("status", "state"), "ticket.status", 0.65),
        (
            ("description", "details", "message", "notes", "additional information"),
            "ticket.summary",
            0.55,
        ),
    )
    for words, token, confidence in ordered_rules:
        if any(word in haystack for word in words):
            resolved = _token_value(token, context)
            if resolved:
                return resolved[0], resolved[1], confidence
    return None


def _select_compatible(field: FormFieldIn, value: str) -> bool:
    field_type = (field.field_type or "").lower()
    if field_type not in {"select", "select-one"}:
        return True
    if not field.options:
        return True
    return any(value.casefold() == option.casefold() for option in field.options)


class FormAutofillService:
    """Data access and suggestion logic for form autofill profiles."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------

    async def list_profiles(self, organization_id: UUID) -> list[FormProfile]:
        result = await self.db.execute(
            select(FormProfile)
            .where(FormProfile.organization_id == organization_id)
            .order_by(FormProfile.updated_at.desc())
        )
        return list(result.scalars().all())

    async def get_profile(
        self, *, organization_id: UUID, profile_id: UUID
    ) -> FormProfile | None:
        result = await self.db.execute(
            select(FormProfile).where(
                FormProfile.id == profile_id,
                FormProfile.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_profile_by_domain(
        self, *, organization_id: UUID, domain: str
    ) -> FormProfile | None:
        result = await self.db.execute(
            select(FormProfile).where(
                FormProfile.organization_id == organization_id,
                FormProfile.domain == domain,
            )
        )
        return result.scalar_one_or_none()

    async def create_profile(
        self,
        *,
        organization_id: UUID,
        created_by: UUID,
        payload: FormProfileCreate,
    ) -> FormProfile:
        domain = normalize_domain(payload.domain)
        _validate_mapping_tokens(payload.field_mappings)
        existing = await self.get_profile_by_domain(
            organization_id=organization_id, domain=domain
        )
        if existing is not None:
            raise AppError(
                code="FORM_PROFILE_EXISTS",
                message="A form profile already exists for this domain.",
                status_code=409,
            )
        profile = FormProfile(
            organization_id=organization_id,
            name=payload.name.strip(),
            domain=domain,
            field_mappings=payload.field_mappings,
            is_active=payload.is_active,
            created_by=created_by,
        )
        self.db.add(profile)
        await self.db.flush()
        return profile

    async def update_profile(
        self, *, profile: FormProfile, payload: FormProfileUpdate
    ) -> FormProfile:
        if payload.name is not None:
            profile.name = payload.name.strip()
        if payload.field_mappings is not None:
            _validate_mapping_tokens(payload.field_mappings)
            profile.field_mappings = payload.field_mappings
        if payload.is_active is not None:
            profile.is_active = payload.is_active
        await self.db.flush()
        return profile

    async def delete_profile(self, *, profile: FormProfile) -> None:
        await self.db.delete(profile)
        await self.db.flush()

    # ------------------------------------------------------------------
    # Suggestions
    # ------------------------------------------------------------------

    async def suggest(
        self,
        *,
        organization_id: UUID,
        agent: User,
        payload: AutofillSuggestRequest,
    ) -> AutofillSuggestResponse:
        domain = normalize_domain(payload.domain)
        conversation, customer = await self._resolve_context(
            organization_id=organization_id,
            conversation_id=payload.conversation_id,
            customer_id=payload.customer_id,
        )
        organization = await self.db.get(Organization, organization_id)
        if organization is None:  # pragma: no cover - guarded by auth dependency
            raise AppError(
                code="ORGANIZATION_NOT_FOUND",
                message="Organization not found.",
                status_code=404,
            )

        context = _Context(
            organization=organization,
            agent=agent,
            customer=customer,
            conversation=conversation,
        )
        profile = await self.get_profile_by_domain(
            organization_id=organization_id, domain=domain
        )
        if profile is not None and not profile.is_active:
            profile = None

        mapping_lookup: dict[str, str] = {}
        if profile is not None:
            for key, token in (profile.field_mappings or {}).items():
                mapping_lookup[_normalise_key(key)] = str(token)

        suggestions: list[AutofillSuggestion] = []
        unmapped: list[str] = []
        for field in payload.fields:
            if _is_sensitive(field) or not _supports_text(field):
                continue

            resolved: tuple[str, str, float] | None = None
            for candidate in (
                field.key,
                field.name,
                field.field_id,
                field.label,
                field.placeholder,
                field.autocomplete,
            ):
                token = mapping_lookup.get(_normalise_key(candidate))
                if token:
                    value = _token_value(token, context)
                    if value:
                        resolved = (value[0], value[1], 1.0)
                        break
            if resolved is None:
                heuristic = _heuristic(field, context)
                if heuristic:
                    resolved = heuristic

            if resolved is None or not _select_compatible(field, resolved[0]):
                unmapped.append(field.key)
                continue

            value, source, confidence = resolved
            suggestions.append(
                AutofillSuggestion(
                    key=field.key,
                    value=value,
                    source=source,
                    confidence=confidence,
                )
            )

        return AutofillSuggestResponse(
            profile_id=profile.id if profile is not None else None,
            suggestions=suggestions,
            unmapped=unmapped,
        )

    async def _resolve_context(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID | None,
        customer_id: UUID | None,
    ) -> tuple[Conversation | None, Customer | None]:
        conversation: Conversation | None = None
        customer: Customer | None = None

        if conversation_id is not None:
            conversation = await self.db.get(Conversation, conversation_id)
            if conversation is None or conversation.organization_id != organization_id:
                raise AppError(
                    code="CONVERSATION_NOT_FOUND",
                    message="Conversation not found.",
                    status_code=404,
                )
            customer = await self.db.get(Customer, conversation.customer_id)
            if customer is not None and customer.organization_id != organization_id:
                customer = None
        elif customer_id is not None:
            customer = await self.db.get(Customer, customer_id)
            if customer is None or customer.organization_id != organization_id:
                raise AppError(
                    code="CUSTOMER_NOT_FOUND",
                    message="Customer not found.",
                    status_code=404,
                )
        return conversation, customer
