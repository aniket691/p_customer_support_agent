"""Tool registry and tester endpoints.

Scoped to `/organizations/{org_id}/tools` with tenant RBAC:
- owner/admin manage tools
- viewer/agent can list and inspect them
- admin can run the schema-validated tester

The tester never bypasses the deterministic executor: approval-gated tools
return a pending approval instead of executing.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import OrgContext, OrgRole, require_org_membership
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.audit_log import ActorType
from app.models.conversation import Conversation
from app.models.tool import Tool
from app.schemas.message import (
    ToolCreate,
    ToolOut,
    ToolTestInput,
    ToolTestOutput,
    ToolUpdate,
)
from app.services.audit_service import AuditService
from app.services.tool_service import ToolConfigError, ToolService, ToolSlugConflictError
from app.tools.executor import ToolExecutor
from app.tools.validation import ToolInputError, ToolSchemaError

router = APIRouter(prefix="/organizations/{org_id}/tools", tags=["tools"])


def _service(db: AsyncSession, settings: Settings) -> ToolService:
    return ToolService(db, settings)


async def _require_tool(
    *, db: AsyncSession, settings: Settings, tool_id: UUID, organization_id: UUID
) -> Tool:
    tool = await _service(db, settings).get_tool(tool_id=tool_id, organization_id=organization_id)
    if tool is None:
        raise AppError(
            code="TOOL_NOT_FOUND",
            message="Tool not found.",
            status_code=404,
        )
    return tool


@router.post("", response_model=ToolOut, status_code=status.HTTP_201_CREATED)
async def create_tool(
    body: ToolCreate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> ToolOut:
    """Register a tool with a strict JSON input schema and safe endpoint."""
    try:
        tool = await _service(db, settings).create_tool(
            organization_id=ctx.organization.id,
            payload=body,
        )
        await AuditService(db).record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="tool.created",
            resource_type="tool",
            resource_id=tool.id,
            details={
                "slug": tool.slug,
                "tool_type": tool.tool_type,
                "risk_level": tool.risk_level,
                "requires_approval": tool.requires_approval,
            },
        )
        await db.commit()
    except ToolSlugConflictError as exc:
        await db.rollback()
        raise AppError(
            code="TOOL_SLUG_CONFLICT",
            message=str(exc),
            status_code=409,
        ) from exc
    except ToolConfigError as exc:
        await db.rollback()
        raise AppError(
            code="INVALID_TOOL_DEFINITION",
            message=str(exc),
            status_code=422,
        ) from exc
    return ToolService.to_out(tool)


@router.get("", response_model=list[ToolOut], status_code=status.HTTP_200_OK)
async def list_tools(
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> list[ToolOut]:
    """List every tool registered by this organization."""
    tools = await _service(db, settings).list_tools(ctx.organization.id)
    return [ToolService.to_out(tool) for tool in tools]


@router.get("/{tool_id}", response_model=ToolOut, status_code=status.HTTP_200_OK)
async def get_tool(
    tool_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> ToolOut:
    """Get one tool definition."""
    tool = await _require_tool(
        db=db,
        settings=settings,
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )
    return ToolService.to_out(tool)


@router.patch("/{tool_id}", response_model=ToolOut, status_code=status.HTTP_200_OK)
async def update_tool(
    tool_id: UUID,
    body: ToolUpdate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> ToolOut:
    """Update a tool definition, including enabling/disabling it."""
    tool = await _require_tool(
        db=db,
        settings=settings,
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )
    try:
        updated = await _service(db, settings).update_tool(tool=tool, payload=body)
        await AuditService(db).record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="tool.updated",
            resource_type="tool",
            resource_id=updated.id,
            details={"slug": updated.slug, "is_enabled": updated.is_enabled},
        )
        await db.commit()
    except ToolConfigError as exc:
        await db.rollback()
        raise AppError(
            code="INVALID_TOOL_DEFINITION",
            message=str(exc),
            status_code=422,
        ) from exc
    return ToolService.to_out(updated)


@router.delete("/{tool_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tool(
    tool_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> None:
    """Delete a tool. Tools with execution history must be disabled instead."""
    tool = await _require_tool(
        db=db,
        settings=settings,
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )
    try:
        await _service(db, settings).delete_tool(tool=tool)
        await AuditService(db).record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="tool.deleted",
            resource_type="tool",
            resource_id=tool.id,
            details={"slug": tool.slug},
        )
        await db.commit()
    except ToolConfigError as exc:
        await db.rollback()
        raise AppError(
            code="TOOL_HAS_EXECUTIONS",
            message=str(exc),
            status_code=409,
        ) from exc


@router.post("/{tool_id}/test", response_model=ToolTestOutput)
async def test_tool(
    tool_id: UUID,
    body: ToolTestInput,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> ToolTestOutput:
    """Run the deterministic gate and execute a low-risk tool."""
    tool = await _require_tool(
        db=db,
        settings=settings,
        tool_id=tool_id,
        organization_id=ctx.organization.id,
    )

    conversation_id = body.conversation_id
    if conversation_id is not None:
        owned = await db.execute(
            select(Conversation.id).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == ctx.organization.id,
            )
        )
        if owned.scalar_one_or_none() is None:
            raise AppError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found.",
                status_code=404,
            )

    try:
        result = await ToolExecutor.execute_gated(
            tool=tool,
            organization_id=ctx.organization.id,
            role=ctx.role,
            input_payload=body.input_payload,
            conversation_id=conversation_id,
            idempotency_key=f"test:{tool.id}:{uuid4()}",
            executed_by_type="human",
            db=db,
            settings=settings,
            approval_reason=f"Admin tester invoked '{tool.slug}'.",
        )
    except (ToolInputError, ToolSchemaError) as exc:
        await db.rollback()
        details = exc.errors if isinstance(exc, ToolInputError) else [str(exc)]
        raise AppError(
            code="INVALID_TOOL_INPUT",
            message="The tool input does not match the registered schema.",
            status_code=422,
            details={"errors": details},
        ) from exc

    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="tool.tested",
        resource_type="tool",
        resource_id=tool.id,
        details={
            "slug": tool.slug,
            "status": result["status"],
            "requires_approval": result.get("requires_approval", False),
        },
    )
    await db.commit()

    return ToolTestOutput(
        success=result["status"] in ("succeeded", "pending_approval", "approval_required"),
        status=result["status"],
        output_payload=result.get("output_payload"),
        duration_ms=result.get("duration_ms", 0),
        error=result.get("error"),
        requires_approval=result.get("requires_approval", False),
        approval_id=result.get("approval_id"),
    )
