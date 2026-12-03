"""Tool registry API endpoints.

Follows API_DESIGN.md v1 contracts for tool management.

Scoped to `{org_id}` with proper RBAC:
- `owner` and `admin` can create/edit/delete tools
- `agent` and `viewer` can view tools and test them
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import OrgRole, require_org_membership
from app.db.session import get_db_session
from app.schemas.message import (
    ToolCreate,
    ToolOut,
    ToolTestInput,
    ToolTestOutput,
    ToolUpdate,
)
from app.services.organization_service import OrganizationService
from app.tools.executor import ToolExecutor

router = APIRouter(prefix="/{org_id}", tags=["tools", "organization"])


# ---------------------------------------------------------------------------
# Tool Registry Endpoints
# ---------------------------------------------------------------------------


@router.post("", response_model=ToolOut, status_code=status.HTTP_201_CREATED)
async def create_tool(
    body: ToolCreate,
    ctx: Any = Depends(require_org_membership(OrgRole.OWNER)),
    db: AsyncSession = Depends(get_db_session),
) -> ToolOut:
    """Create a new tool for the organization (owner only)."""

    tool = await OrganizationService(db).create_tool(
        organization_id=ctx.organization.id,
        name=body.name,
        slug=body.slug,
        description=body.description,
        tool_type=body.tool_type,
        endpoint_url=body.endpoint_url,
        http_method=body.http_method,
        input_schema=body.input_schema,
        output_schema=body.output_schema,
        required_permission=body.required_permission,
        risk_level=body.risk_level,
        requires_approval=body.requires_approval,
        timeout_ms=body.timeout_ms,
    )
    return tool


@router.get("", response_model=list[ToolOut], status_code=status.HTTP_200_OK)
async def list_tools(
    ctx: Any = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ToolOut]:
    """List all tools for the organization."""

    tools = await OrganizationService(db).list_tools(
        organization_id=ctx.organization.id,
    )
    return tools


@router.get("/{tool_id}", response_model=ToolOut, status_code=status.HTTP_200_OK)
async def get_tool(
    tool_id: UUID,
    ctx: Any = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> ToolOut:
    """Get a specific tool by ID."""

    tool = await OrganizationService(db).get_tool(
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )
    return tool


@router.patch("/{tool_id}", response_model=ToolOut, status_code=status.HTTP_200_OK)
async def update_tool(
    tool_id: UUID,
    body: ToolUpdate,
    ctx: Any = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> ToolOut:
    """Update a tool (admin only)."""

    tool = await OrganizationService(db).update_tool(
        tool_id=tool_id,
        organization_id=ctx.organization.id,
        payload=body,
    )
    return tool


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tool(
    tool_id: UUID,
    ctx: Any = Depends(require_org_membership(OrgRole.OWNER)),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a tool (owner only)."""

    await OrganizationService(db).delete_tool(
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )
    return None


# ---------------------------------------------------------------------------
# Tool Test Endpoint
# ---------------------------------------------------------------------------


@router.post("/{tool_id}/test", response_model=ToolTestOutput, status_code=status.HTTP_200_OK)
async def test_tool(
    tool_id: UUID,
    body: ToolTestInput,
    ctx: Any = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> ToolTestOutput:
    """Test a tool execution with given input payload.

    - `agent` role can test tools (may trigger approval if required)
    - Results are masked (no secrets returned)
    """
    from uuid import uuid4

    # Get the tool
    await OrganizationService(db).get_tool(
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )

    # Execute with approval check
    result = await ToolExecutor.execute_with_approval_check(
        tool_id=tool_id,
        conversation_id=ctx.conversation_id or UUID("00000000-0000-0000-0000-000000000000"),
        agent_run_id=uuid4(),
        input_payload=body.input_payload,
        db_session=db,
        current_user=ctx.user,
    )

    # Build response - mask any sensitive data
    output_payload = result.get("output_payload", {})
    error = result.get("error")

    # Mask sensitive fields in output if it's a dict
    if isinstance(output_payload, dict):
        masked_payload = _mask_sensitive_dict(output_payload)
    else:
        masked_payload = output_payload

    return {
        "success": result["status"] in ("succeeded", "waiting_approval"),
        "status": result["status"],
        "output_payload": masked_payload,
        "duration_ms": result.get("duration_ms", 0),
        "error": error,
        "requires_approval": result.get("requires_approval", False),
        "approval_id": result.get("approval_id"),
    }


def _mask_sensitive_dict(d: dict) -> dict:
    """Recursively mask sensitive fields in a dict."""
    masked = {}
    for key, value in d.items():
        key_lower = key.lower()
        if any(
            s in key_lower for s in ("api_key", "secret", "password", "token", "credential", "auth")
        ):
            masked[key] = "***MASKED***"
        elif isinstance(value, dict):
            masked[key] = _mask_sensitive_dict(value)
        elif isinstance(value, list):
            masked[key] = [
                _mask_sensitive_dict(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            masked[key] = value
    return masked
