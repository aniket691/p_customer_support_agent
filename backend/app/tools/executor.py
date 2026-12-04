"""Deterministic tool executor.

Every invocation goes through this service:
1. Tenant ownership and enablement are re-checked.
2. Input arguments are validated against the tool's JSON Schema.
3. SSRF/egress rules are re-checked after DNS resolution.
4. High-risk or approval-gated tools create a pending execution + approval.
5. The call is bounded by timeout and response size, and recorded in
   `tool_executions` with an idempotency key.
"""

from __future__ import annotations

import json
import time
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import CredentialDecryptionError, decrypt_auth_config
from app.models.organization import OrgRole
from app.models.tool import Tool
from app.models.tool_execution import ToolExecution, ToolExecutionStatus
from app.services.approval_service import ApprovalService
from app.tools.permission import ToolPermissionService
from app.tools.ssrf import SSRFBlockedError, assert_public_endpoint
from app.tools.validation import ToolInputError, validate_tool_input

_MAX_RESPONSE_BYTES = 64 * 1024
_FORBIDDEN_HEADERS = {
    "host",
    "content-length",
    "transfer-encoding",
    "connection",
    "keep-alive",
    "upgrade",
}
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def mask_sensitive_dict(value: Any) -> Any:
    """Recursively mask secret-looking keys in a tool response."""
    if isinstance(value, dict):
        masked: dict[str, Any] = {}
        for key, item in value.items():
            lowered = key.lower()
            if any(
                marker in lowered
                for marker in (
                    "api_key",
                    "secret",
                    "password",
                    "token",
                    "credential",
                    "authorization",
                )
            ):
                masked[key] = "***MASKED***"
            else:
                masked[key] = mask_sensitive_dict(item)
        return masked
    if isinstance(value, list):
        return [mask_sensitive_dict(item) for item in value]
    return value


class ToolExecutor:
    """Runs authorized tool calls and records the outcome."""

    @classmethod
    async def execute_gated(
        cls,
        *,
        tool: Tool,
        organization_id: UUID,
        role: OrgRole,
        input_payload: dict[str, Any],
        db: AsyncSession,
        conversation_id: UUID | None = None,
        agent_run_id: UUID | None = None,
        idempotency_key: str | None = None,
        executed_by_type: str = "ai",
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Any = None,
        approval_reason: str | None = None,
    ) -> dict[str, Any]:
        """Validate and either execute now or create an approval request."""
        decision = ToolPermissionService.check_tool_access(
            tool=tool,
            organization_id=organization_id,
            role=role,
        )
        if not decision["can_execute"]:
            return {
                "status": "blocked",
                "error": decision["permission_error"],
                "requires_approval": False,
                "approval_id": None,
            }

        validate_tool_input(tool.input_schema, input_payload)
        key = idempotency_key or f"{tool.id}:{uuid4()}"

        if decision["requires_approval"]:
            return await cls._create_approval(
                tool=tool,
                organization_id=organization_id,
                input_payload=input_payload,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                idempotency_key=key,
                db=db,
                approval_reason=approval_reason,
            )

        return await cls.execute(
            tool=tool,
            organization_id=organization_id,
            input_payload=input_payload,
            idempotency_key=key,
            db=db,
            conversation_id=conversation_id,
            agent_run_id=agent_run_id,
            executed_by_type=executed_by_type,
            settings=settings,
            transport=transport,
            resolver=resolver,
        )

    @classmethod
    async def execute(
        cls,
        *,
        tool: Tool,
        organization_id: UUID,
        input_payload: dict[str, Any],
        idempotency_key: str,
        db: AsyncSession,
        conversation_id: UUID | None = None,
        agent_run_id: UUID | None = None,
        executed_by_type: str = "ai",
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Any = None,
    ) -> dict[str, Any]:
        """Execute an authorized tool call with idempotency and auditing."""
        if tool.organization_id != organization_id:
            return {
                "status": "blocked",
                "error": "Tool not found or not accessible.",
                "requires_approval": False,
                "approval_id": None,
            }
        if not tool.is_enabled:
            return {
                "status": "blocked",
                "error": "Tool is disabled.",
                "requires_approval": False,
                "approval_id": None,
            }
        validate_tool_input(tool.input_schema, input_payload)

        existing = await cls._find_execution(
            organization_id=organization_id,
            idempotency_key=idempotency_key,
            db=db,
        )
        if existing is not None:
            return cls._result_from_execution(existing, replayed=True)

        execution = ToolExecution(
            organization_id=organization_id,
            conversation_id=conversation_id,
            tool_id=tool.id,
            agent_run_id=agent_run_id,
            idempotency_key=idempotency_key[:128],
            input_payload=input_payload,
            status=ToolExecutionStatus.RUNNING.value,
            executed_by_type=executed_by_type,
        )
        db.add(execution)
        await db.flush()

        return await cls._run_execution(
            execution=execution,
            tool=tool,
            input_payload=input_payload,
            settings=settings or get_settings(),
            transport=transport,
            resolver=resolver,
            db=db,
        )

    @classmethod
    async def execute_approved(
        cls,
        *,
        execution: ToolExecution,
        tool: Tool,
        db: AsyncSession,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Any = None,
    ) -> dict[str, Any]:
        """Run a pending execution after a human approved it."""
        if execution.status in {
            ToolExecutionStatus.SUCCEEDED.value,
            ToolExecutionStatus.FAILED.value,
            ToolExecutionStatus.REJECTED.value,
        }:
            return cls._result_from_execution(execution, replayed=True)
        execution.executed_by_type = "human_approved"
        return await cls._run_execution(
            execution=execution,
            tool=tool,
            input_payload=execution.input_payload,
            settings=settings or get_settings(),
            transport=transport,
            resolver=resolver,
            db=db,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    async def _find_execution(
        *,
        organization_id: UUID,
        idempotency_key: str,
        db: AsyncSession,
    ) -> ToolExecution | None:
        result = await db.execute(
            select(ToolExecution).where(
                ToolExecution.organization_id == organization_id,
                ToolExecution.idempotency_key == idempotency_key[:128],
            )
        )
        return result.scalar_one_or_none()

    @classmethod
    async def _create_approval(
        cls,
        *,
        tool: Tool,
        organization_id: UUID,
        input_payload: dict[str, Any],
        conversation_id: UUID | None,
        agent_run_id: UUID | None,
        idempotency_key: str,
        db: AsyncSession,
        approval_reason: str | None,
    ) -> dict[str, Any]:
        if conversation_id is None:
            return {
                "status": "approval_required",
                "error": "This tool requires human approval, which needs a conversation context.",
                "requires_approval": True,
                "approval_id": None,
            }

        existing = await cls._find_execution(
            organization_id=organization_id,
            idempotency_key=idempotency_key,
            db=db,
        )
        if existing is not None:
            return cls._result_from_execution(existing, replayed=True)

        execution = ToolExecution(
            organization_id=organization_id,
            conversation_id=conversation_id,
            tool_id=tool.id,
            agent_run_id=agent_run_id,
            idempotency_key=idempotency_key[:128],
            input_payload=input_payload,
            status=ToolExecutionStatus.PENDING_APPROVAL.value,
            executed_by_type="ai",
        )
        db.add(execution)
        await db.flush()

        approval = await ApprovalService(db).create_approval_request(
            tool_execution_id=execution.id,
            conversation_id=conversation_id,
            agent_run_id=agent_run_id,
            tool_slug=tool.slug,
            input_payload=input_payload,
            organization_id=organization_id,
            risk_level=tool.risk_level,
            required_permission=tool.required_permission,
            reason=approval_reason or f"Tool '{tool.slug}' requires human approval.",
        )
        await db.flush()

        return {
            "status": ToolExecutionStatus.PENDING_APPROVAL.value,
            "error": None,
            "requires_approval": True,
            "approval_id": approval["approval_id"],
            "execution_id": str(execution.id),
        }

    @classmethod
    async def _run_execution(
        cls,
        *,
        execution: ToolExecution,
        tool: Tool,
        input_payload: dict[str, Any],
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None,
        resolver: Any,
        db: AsyncSession,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        execution.status = ToolExecutionStatus.RUNNING.value

        if tool.tool_type == "builtin":
            return await cls._fail(
                execution,
                db,
                started,
                "Built-in tool execution is not available yet.",
            )
        if not tool.endpoint_url:
            return await cls._fail(execution, db, started, "Tool has no endpoint URL.")

        method = (tool.http_method or "POST").upper()
        if method not in _ALLOWED_METHODS:
            return await cls._fail(execution, db, started, "Unsupported HTTP method.")

        headers = {
            "User-Agent": "AegisSupport/1.0",
            "Accept": "application/json, text/plain;q=0.9",
        }
        if method != "GET":
            headers["Content-Type"] = "application/json"
        if tool.auth_config_encrypted:
            try:
                auth_config = decrypt_auth_config(tool.auth_config_encrypted, settings)
            except CredentialDecryptionError as exc:
                return await cls._fail(execution, db, started, str(exc))
            for name, value in (auth_config.get("headers") or {}).items():
                if name.lower() not in _FORBIDDEN_HEADERS:
                    headers[name] = value

        resolve = resolver or assert_public_endpoint
        try:
            await resolve(tool.endpoint_url)
        except SSRFBlockedError as exc:
            return await cls._fail(execution, db, started, str(exc))

        try:
            async with httpx.AsyncClient(
                timeout=tool.timeout_ms / 1000,
                follow_redirects=False,
                transport=transport,
            ) as client:
                request_kwargs: dict[str, Any] = {"headers": headers}
                if method == "GET":
                    request_kwargs["params"] = input_payload
                else:
                    request_kwargs["json"] = input_payload

                async with client.stream(method, tool.endpoint_url, **request_kwargs) as response:
                    body, truncated = await cls._read_bounded(response)
                    status_code = response.status_code
                    content_type = response.headers.get("content-type", "")
        except httpx.TimeoutException:
            return await cls._fail(
                execution,
                db,
                started,
                f"Tool execution timed out after {tool.timeout_ms}ms.",
            )
        except httpx.HTTPError as exc:
            return await cls._fail(execution, db, started, f"Tool request failed: {exc}")
        except Exception as exc:  # pragma: no cover - defensive boundary
            return await cls._fail(execution, db, started, f"Tool request failed: {exc}")

        parsed: Any
        if "json" in content_type.lower() or body.lstrip().startswith((b"{", b"[")):
            try:
                parsed = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                parsed = body.decode("utf-8", errors="replace")
        else:
            parsed = body.decode("utf-8", errors="replace")

        output_payload = {
            "status_code": status_code,
            "body": mask_sensitive_dict(parsed),
            "truncated": truncated,
        }
        duration_ms = int((time.perf_counter() - started) * 1000)
        execution.duration_ms = duration_ms
        execution.output_payload = output_payload
        execution.completed_at = _now()
        if 200 <= status_code < 300:
            execution.status = ToolExecutionStatus.SUCCEEDED.value
            execution.error_message = None
            error = None
        else:
            execution.status = ToolExecutionStatus.FAILED.value
            error = f"Tool returned HTTP {status_code}."
            execution.error_message = error
        await db.flush()
        return {
            "status": execution.status,
            "output_payload": output_payload,
            "duration_ms": duration_ms,
            "error": error,
            "execution_id": str(execution.id),
            "requires_approval": False,
            "approval_id": None,
        }

    @staticmethod
    async def _read_bounded(response: httpx.Response) -> tuple[bytes, bool]:
        buffer = bytearray()
        truncated = False
        async for chunk in response.aiter_bytes():
            remaining = _MAX_RESPONSE_BYTES - len(buffer)
            if len(chunk) > remaining:
                buffer.extend(chunk[:remaining])
                truncated = True
                break
            buffer.extend(chunk)
        return bytes(buffer), truncated

    @staticmethod
    async def _fail(
        execution: ToolExecution,
        db: AsyncSession,
        started: float,
        message: str,
    ) -> dict[str, Any]:
        execution.status = ToolExecutionStatus.FAILED.value
        execution.error_message = message[:1000]
        execution.duration_ms = int((time.perf_counter() - started) * 1000)
        execution.completed_at = _now()
        await db.flush()
        return {
            "status": execution.status,
            "output_payload": None,
            "duration_ms": execution.duration_ms,
            "error": message,
            "execution_id": str(execution.id),
            "requires_approval": False,
            "approval_id": None,
        }

    @staticmethod
    def _result_from_execution(execution: ToolExecution, *, replayed: bool) -> dict[str, Any]:
        status = execution.status
        return {
            "status": status,
            "output_payload": execution.output_payload,
            "duration_ms": execution.duration_ms or 0,
            "error": execution.error_message,
            "execution_id": str(execution.id),
            "requires_approval": status == ToolExecutionStatus.PENDING_APPROVAL.value,
            "approval_id": None,
            "replayed": replayed,
        }


def _now() -> Any:
    from datetime import UTC, datetime

    return datetime.now(UTC)


__all__ = [
    "ToolExecutor",
    "ToolInputError",
    "mask_sensitive_dict",
]
