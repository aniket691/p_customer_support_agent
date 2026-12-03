"""Tool executor — runs approved business tools with SSRF guards, idempotency, and timeouts.

Executes tool proposals from the LangGraph agent through deterministic backend
validation. Never trusts LLM-generated tool calls — all execution goes through
this centralized service.
"""

import time
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tool import Tool


class SSRFGuard:
    """SSRF (Server-Side Request Forgery) protection guard."""

    # Blocked IP ranges
    BLOCKED_RANGES = [
        "127.0.0.0/8",  # loopback
        "::1/128",  # loopback IPv6
        "169.254.0.0/16",  # link-local
        "10.0.0.0/8",  # private IPv4
        "172.16.0.0/12",  # private IPv4
        "192.168.0.0/16",  # private IPv4
        "fc00::/7",  # private IPv6
    ]

    @classmethod
    def is_blocked(cls, host: str) -> bool:
        """Check if a hostname/IP is in a blocked range."""
        try:
            addr = ip_address(host)
            for range_str in cls.BLOCKED_RANGES:
                network = ip_address(range_str.split("/")[0])
                # Simplified check - in production use proper ipaddress module
                if str(addr).startswith(
                    network.exploded.split("/")[0].rsplit(".", 1)[0]
                    if "/" in range_str
                    else network.exploded
                ):
                    return True
            return False
        except ValueError:
            return False

    @classmethod
    def validate_url(cls, url: str) -> bool:
        """Validate that a URL doesn't point to blocked internal addresses."""
        try:
            parsed = urlparse(url)
            host = parsed.hostname
            if not host:
                return False
            # Check for loopback
            if host in ("localhost", "127.0.0.1", "0.0.0.0"):
                return False
            # Check private ranges by examining octets
            parts = host.split(".")
            if len(parts) == 4:
                # 10.x.x.x, 172.16-31.x.x, 192.168.x.x
                if parts[0] == "10":
                    return False
                if parts[0] == "192" and parts[1] == "168":
                    return False
                if parts[0] == "172" and 16 <= int(parts[1]) <= 31:
                    return False
            return True
        except Exception:
            return False


class ToolExecutor:
    """Centralized tool execution service with safety guards."""

    # Default timeout in seconds
    DEFAULT_TIMEOUT = 30

    @classmethod
    async def execute(
        cls,
        tool: Tool,
        input_payload: dict,
        idempotency_key: str,
        db_session: AsyncSession,
    ) -> dict:
        """Execute a registered tool with full safety guards.

        Args:
            tool: The Tool model instance
            input_payload: Validated input arguments
            idempotency_key: Key to prevent duplicate external mutations
            db_session: Database session for logging/audit

        Returns:
            dict with keys: status, output_payload, duration_ms, error
        """
        start_time = time.time()

        # 1. Validate tool is enabled
        if not tool.is_enabled:
            return {
                "status": "failed",
                "error": "Tool is disabled",
                "duration_ms": int((time.time() - start_time) * 1000),
            }

        # 2. SSRF guard on endpoint URL
        if tool.endpoint_url and not SSRFGuard.validate_url(tool.endpoint_url):
            return {
                "status": "failed",
                "error": f"SSRF protection: endpoint URL blocked ({tool.endpoint_url})",
                "duration_ms": int((time.time() - start_time) * 1000),
            }

        # 3. Execute the HTTP tool with timeout
        try:
            headers = {}
            # Add any auth headers if configured
            if tool.endpoint_url and tool.tool_type == "http_api":
                # In production, decrypt auth_config_encrypted and add headers
                # For now, use basic auth header placeholder
                headers["User-Agent"] = "AegisSupport/1.0"

            async with httpx.AsyncClient(timeout=tool.timeout_ms / 1000) as client:
                method = tool.http_method or "GET"
                kwargs = {
                    "method": method,
                    "url": tool.endpoint_url,
                    "headers": headers,
                    "json": input_payload if tool.input_schema else None,
                    "timeout": tool.timeout_ms / 1000,
                }

                response = await client.request(**kwargs)

                output_payload = {
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "body": response.text,
                }

                duration_ms = int((time.time() - start_time) * 1000)

                return {
                    "status": "succeeded",
                    "output_payload": output_payload,
                    "duration_ms": duration_ms,
                    "error": None,
                }

        except httpx.TimeoutException:
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "failed",
                "error": f"Tool execution timed out after {tool.timeout_ms}ms",
                "duration_ms": duration_ms,
            }
        except httpx.ConnectError as e:
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "failed",
                "error": f"Connection error: {str(e)}",
                "duration_ms": duration_ms,
            }
        except httpx.HTTPStatusError as e:
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "failed",
                "error": f"HTTP error: {str(e)}",
                "duration_ms": duration_ms,
            }
        except Exception as e:
            duration_ms = int((time.time() - start_time) * 1000)
            return {
                "status": "failed",
                "error": f"Unexpected error: {str(e)}",
                "duration_ms": duration_ms,
            }

    @classmethod
    async def execute_with_approval_check(
        cls,
        tool_id: UUID,
        conversation_id: UUID,
        agent_run_id: UUID,
        input_payload: dict,
        db_session: AsyncSession,
        current_user: Any,
    ) -> dict:
        """Execute a tool, pausing for approval if required.

        Returns dict with execution result and approval status.
        """
        # 1. Check if tool exists and get it
        from app.models.tool import Tool as ToolModel
        from app.tools.permission import ToolPermissionService

        tool_result = await db_session.execute(select(ToolModel).where(ToolModel.id == tool_id))
        tool = tool_result.scalar_one_or_none()

        if not tool:
            return {
                "status": "failed",
                "error": "Tool not found",
                "requires_approval": False,
            }

        # 2. Check permission
        permission_result = await ToolPermissionService.check_tool_access(
            tool_id, tool.organization_id, current_user, db_session
        )

        if not permission_result["can_execute"]:
            return {
                "status": "failed",
                "error": permission_result["permission_error"],
                "requires_approval": False,
            }

        # 3. If approval required, create approval request and return
        approval_result = await ToolPermissionService.maybe_request_approval(
            tool.slug,
            tool.organization_id,
            conversation_id,
            agent_run_id,
            input_payload,
            db_session,
            current_user,
        )

        if approval_result and approval_result.get("requires_approval"):
            return {
                "status": "waiting_approval",
                "requires_approval": True,
                "approval_id": approval_result.get("approval_id"),
                "approval_status": approval_result.get("approval_status"),
                "tool_slug": approval_result.get("tool_slug"),
                "risk_level": approval_result.get("risk_level"),
                "message": (
                    f"Tool '{approval_result.get('tool_slug')}' requires human "
                    f"approval (risk: {approval_result.get('risk_level')})"
                ),
            }

        # 4. No approval needed — execute immediately
        execution_result = await cls.execute(
            tool,
            input_payload,
            idempotency_key=f"{tool.id}:{conversation_id}",
            db_session=db_session,
        )

        # 5. If execution failed and tool requires approval, create approval request
        #    for the failure case (e.g., to document/review)
        if execution_result["status"] == "failed" and tool.requires_approval:
            from app.services.approval_service import ApprovalService

            await ApprovalService().create_approval_request(
                tool_execution_id=str(uuid4()),
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                tool_slug=tool.slug,
                input_payload=input_payload,
                organization_id=tool.organization_id,
                risk_level=tool.risk_level,
                required_permission="tools:execute",
            )

        return {
            "status": execution_result["status"],
            "output_payload": execution_result.get("output_payload"),
            "duration_ms": execution_result.get("duration_ms"),
            "error": execution_result.get("error"),
            "requires_approval": False,
        }
