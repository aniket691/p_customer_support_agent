"""Tenant-scoped tool registry service.

Owns tool CRUD, strict schema/URL validation, credential encryption, and
serialization that never leaks secrets. Execution lives in
`app.tools.executor`; this service only manages definitions.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import encrypt_auth_config
from app.models.tool import Tool
from app.schemas.message import ToolCreate, ToolOut, ToolUpdate
from app.tools.ssrf import SSRFBlockedError, validate_endpoint_url
from app.tools.validation import ToolSchemaError, validate_input_schema

_MAX_AUTH_HEADERS = 20
_MAX_AUTH_BYTES = 8 * 1024


class ToolConfigError(ValueError):
    """Raised when a tool definition is structurally unsafe."""


class ToolSlugConflictError(ToolConfigError):
    """Raised when a slug already exists inside the organization."""


def _normalize_auth_config(config: dict[str, Any] | None) -> dict[str, Any] | None:
    """Validate the outbound auth config shape before encrypting it."""
    if config is None:
        return None
    if not isinstance(config, dict):
        raise ToolConfigError("auth_config must be a JSON object.")
    unknown = set(config) - {"headers"}
    if unknown:
        raise ToolConfigError(
            "auth_config only supports a 'headers' object; unsupported keys: "
            + ", ".join(sorted(unknown))
        )
    headers = config.get("headers", {})
    if not isinstance(headers, dict):
        raise ToolConfigError("auth_config.headers must be an object.")
    if len(headers) > _MAX_AUTH_HEADERS:
        raise ToolConfigError(f"auth_config.headers supports at most {_MAX_AUTH_HEADERS} headers.")
    normalized: dict[str, str] = {}
    for name, value in headers.items():
        if not isinstance(name, str) or not isinstance(value, str):
            raise ToolConfigError("auth_config header names and values must be strings.")
        if not name.strip() or any(char in name for char in "\r\n:"):
            raise ToolConfigError("auth_config contains an invalid header name.")
        if any(char in value for char in "\r\n"):
            raise ToolConfigError("auth_config contains an invalid header value.")
        normalized[name.strip()] = value
    serialized = str(normalized)
    if len(serialized.encode("utf-8")) > _MAX_AUTH_BYTES:
        raise ToolConfigError("auth_config is too large.")
    return {"headers": normalized}


def _validate_definition(
    *,
    tool_type: str,
    endpoint_url: str | None,
    input_schema: dict[str, Any],
) -> None:
    try:
        validate_input_schema(input_schema)
    except ToolSchemaError as exc:
        raise ToolConfigError(str(exc)) from exc
    if tool_type == "builtin":
        if endpoint_url:
            raise ToolConfigError("Built-in tools must not define an endpoint URL.")
        return
    if not endpoint_url:
        raise ToolConfigError("HTTP and webhook tools require an endpoint URL.")
    try:
        validate_endpoint_url(endpoint_url)
    except SSRFBlockedError as exc:
        raise ToolConfigError(str(exc)) from exc


class ToolService:
    """CRUD for organization-owned tool definitions."""

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    async def list_tools(self, organization_id: UUID) -> list[Tool]:
        result = await self.db.execute(
            select(Tool)
            .where(Tool.organization_id == organization_id)
            .order_by(Tool.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_tool(self, *, tool_id: UUID, organization_id: UUID) -> Tool | None:
        result = await self.db.execute(
            select(Tool).where(
                Tool.id == tool_id,
                Tool.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_slug(self, *, slug: str, organization_id: UUID) -> Tool | None:
        result = await self.db.execute(
            select(Tool).where(
                Tool.slug == slug,
                Tool.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_tool(self, *, organization_id: UUID, payload: ToolCreate) -> Tool:
        _validate_definition(
            tool_type=payload.tool_type,
            endpoint_url=payload.endpoint_url,
            input_schema=payload.input_schema,
        )
        auth_config = _normalize_auth_config(payload.auth_config)

        existing = await self.get_by_slug(slug=payload.slug, organization_id=organization_id)
        if existing is not None:
            raise ToolSlugConflictError(f"A tool with slug '{payload.slug}' already exists.")

        tool = Tool(
            organization_id=organization_id,
            name=payload.name.strip(),
            slug=payload.slug,
            description=payload.description.strip(),
            tool_type=payload.tool_type,
            endpoint_url=payload.endpoint_url.strip() if payload.endpoint_url else None,
            http_method=payload.http_method,
            input_schema=payload.input_schema,
            output_schema=payload.output_schema,
            auth_config_encrypted=(
                encrypt_auth_config(auth_config, self.settings) if auth_config else None
            ),
            required_permission=payload.required_permission,
            risk_level=payload.risk_level,
            requires_approval=payload.requires_approval,
            timeout_ms=payload.timeout_ms,
            is_enabled=True,
        )
        self.db.add(tool)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise ToolSlugConflictError(
                f"A tool with slug '{payload.slug}' already exists."
            ) from exc
        return tool

    async def update_tool(self, *, tool: Tool, payload: ToolUpdate) -> Tool:
        data = payload.model_dump(exclude_unset=True)

        if "input_schema" in data and data["input_schema"] is not None:
            try:
                validate_input_schema(data["input_schema"])
            except ToolSchemaError as exc:
                raise ToolConfigError(str(exc)) from exc
        if "endpoint_url" in data and data["endpoint_url"] is not None:
            try:
                validate_endpoint_url(data["endpoint_url"])
            except SSRFBlockedError as exc:
                raise ToolConfigError(str(exc)) from exc
        if "auth_config" in data:
            auth_config = _normalize_auth_config(data.pop("auth_config"))
            tool.auth_config_encrypted = (
                encrypt_auth_config(auth_config, self.settings) if auth_config else None
            )

        for field, value in data.items():
            if value is not None:
                setattr(tool, field, value.strip() if isinstance(value, str) else value)

        if tool.tool_type == "builtin" and tool.endpoint_url:
            raise ToolConfigError("Built-in tools must not define an endpoint URL.")
        if tool.tool_type != "builtin" and not tool.endpoint_url:
            raise ToolConfigError("HTTP and webhook tools require an endpoint URL.")

        await self.db.flush()
        return tool

    async def delete_tool(self, *, tool: Tool) -> None:
        await self.db.delete(tool)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise ToolConfigError(
                "This tool has execution history. Disable it instead of deleting it."
            ) from exc

    @staticmethod
    def to_out(tool: Tool) -> ToolOut:
        return ToolOut(
            id=tool.id,
            organization_id=tool.organization_id,
            name=tool.name,
            slug=tool.slug,
            description=tool.description,
            tool_type=tool.tool_type,
            endpoint_url=tool.endpoint_url,
            http_method=tool.http_method,
            input_schema=tool.input_schema,
            output_schema=tool.output_schema,
            required_permission=tool.required_permission,
            risk_level=tool.risk_level,
            requires_approval=tool.requires_approval,
            timeout_ms=tool.timeout_ms,
            is_enabled=tool.is_enabled,
            has_auth_config=bool(tool.auth_config_encrypted),
            created_at=tool.created_at,
            updated_at=tool.updated_at,
        )
