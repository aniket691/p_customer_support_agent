"""Approval and escalation API endpoints.

Scoped to `{org_id}` with proper RBAC:
- `owner`, `admin`, `agent` can view/approve/reject approvals
- `viewer` can view approvals only
- Customers can request escalation via portal
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.dependencies import OrgContext, OrgRole, get_current_user, require_org_membership
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.audit_log import ActorType
from app.models.tool import Tool
from app.models.tool_execution import ToolExecution
from app.models.user import User
from app.schemas.message import (
    ApprovalApprove,
    ApprovalReject,
    ApprovalRequestOut,
    EscalateRequest,
    EscalateResponse,
    EscalationOut,
)
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.escalation_service import EscalationService
from app.tools.executor import ToolExecutor

router = APIRouter(prefix="/{org_id}", tags=["approvals", "escalations"])


# ---------------------------------------------------------------------------
# Approval Request Endpoints
# ---------------------------------------------------------------------------


@router.get("/approvals", response_model=list[ApprovalRequestOut], status_code=status.HTTP_200_OK)
async def list_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[ApprovalRequestOut]:
    """List approval requests for the organization."""
    return await ApprovalService(db).list_approvals(
        organization_id=ctx.organization.id,
        status=status_filter,
    )


@router.get(
    "/approvals/{approval_id}", response_model=ApprovalRequestOut, status_code=status.HTTP_200_OK
)
async def get_approval(
    approval_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> ApprovalRequestOut:
    """Get a specific approval request."""
    approval = await ApprovalService(db).get_approval(
        approval_id=approval_id,
        organization_id=ctx.organization.id,
    )
    if not approval:
        raise AppError(
            code="APPROVAL_NOT_FOUND",
            message="Approval request not found.",
            status_code=404,
        )
    return approval


@router.post(
    "/approvals/{approval_id}/approve",
    response_model=ApprovalRequestOut,
    status_code=status.HTTP_200_OK,
)
async def approve_approval(
    approval_id: UUID,
    body: ApprovalApprove,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> ApprovalRequestOut:
    """Approve a request and run the pending tool execution once."""
    service = ApprovalService(db)
    approval = await service.approve_approval(
        approval_id=approval_id,
        organization_id=ctx.organization.id,
        reviewer_id=ctx.user.id,
        note=body.note,
    )
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="approval.approved",
        resource_type="approval_request",
        resource_id=approval_id,
        details={"tool_slug": approval["tool_slug"], "risk_level": approval["risk_level"]},
    )
    await db.commit()

    execution_id = approval.get("tool_execution_id")
    if execution_id:
        execution = await db.get(ToolExecution, UUID(execution_id))
        if execution is not None:
            tool = await db.get(Tool, execution.tool_id)
            if tool is not None:
                await ToolExecutor.execute_approved(
                    execution=execution,
                    tool=tool,
                    db=db,
                    settings=settings,
                )
                await db.commit()

    refreshed = await service.get_approval(
        approval_id=approval_id,
        organization_id=ctx.organization.id,
    )
    return refreshed or approval


@router.post(
    "/approvals/{approval_id}/reject",
    response_model=ApprovalRequestOut,
    status_code=status.HTTP_200_OK,
)
async def reject_approval(
    approval_id: UUID,
    body: ApprovalReject,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
) -> ApprovalRequestOut:
    """Reject a request and mark its tool execution rejected."""
    approval = await ApprovalService(db).reject_approval(
        approval_id=approval_id,
        organization_id=ctx.organization.id,
        reviewer_id=ctx.user.id,
        note=body.note,
    )
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="approval.rejected",
        resource_type="approval_request",
        resource_id=approval_id,
        details={"tool_slug": approval["tool_slug"], "note": body.note},
    )
    await db.commit()
    return approval


# ---------------------------------------------------------------------------
# Escalation Endpoints
# ---------------------------------------------------------------------------


@router.post("/escalations", response_model=EscalationOut, status_code=status.HTTP_201_CREATED)
async def create_escalation(
    body: EscalateRequest,
    ctx: Any = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> EscalationOut:
    """Create a new escalation (agent can initiate, customer can too via portal)."""

    service = EscalationService(db)
    escalation = await service.create_escalation(
        conversation_id=body.conversation_id,
        customer_id=ctx.user.id,
        reason=body.reason,
        reason_detail=body.reason_detail,
    )
    return escalation


@router.get("/escalations", response_model=list[EscalationOut], status_code=status.HTTP_200_OK)
async def list_escalations(
    ctx: Any = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[EscalationOut]:
    """List escalations for the organization."""

    service = EscalationService(db)
    escalations = await service.list_escalations(org_id=ctx.organization.id)
    return escalations


@router.get("/escalations/{esc_id}", response_model=EscalationOut, status_code=status.HTTP_200_OK)
async def get_escalation(
    esc_id: UUID,
    ctx: Any = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> EscalationOut:
    """Get a specific escalation."""

    service = EscalationService(db)
    escalation = await service.get_escalation(esc_id=esc_id)
    if not escalation:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Escalation not found")
    return escalation


@router.post(
    "/escalations/{esc_id}/assign", response_model=EscalationOut, status_code=status.HTTP_200_OK
)
async def assign_escalation(
    esc_id: UUID,
    body: dict,  # assigned_to: UUID
    ctx: Any = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> EscalationOut:
    """Assign escalation to a support agent (admin only)."""

    service = EscalationService(db)
    escalation = await service.assign_escalation(
        esc_id=esc_id,
        assigned_to=UUID(body.get("assigned_to")) if body.get("assigned_to") else None,
    )
    return escalation


@router.post(
    "/escalations/{esc_id}/resolve", response_model=EscalationOut, status_code=status.HTTP_200_OK
)
async def resolve_escalation(
    esc_id: UUID,
    body: dict,  # resolution_notes: str
    ctx: Any = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> EscalationOut:
    """Resolve an escalation (agent can resolve)."""

    service = EscalationService(db)
    escalation = await service.resolve_escalation(
        esc_id=esc_id,
        resolution_notes=body.get("resolution_notes"),
    )
    return escalation


# ---------------------------------------------------------------------------
# Customer Escalation Portal Endpoint
# ---------------------------------------------------------------------------


@router.post(
    "/conversations/{conv_id}/escalate",
    response_model=EscalateResponse,
    status_code=status.HTTP_200_OK,
)
async def customer_escalate_portal(
    conv_id: UUID,
    body: EscalateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    escalation_service: Any = Depends(),  # EscalationService dependency
) -> EscalateResponse:
    """Customer-initiated escalation from the portal."""

    esc = await escalation_service.create_escalation(
        conversation_id=conv_id,
        customer_id=current_user.id,
        reason=body.reason or "customer_requested",
    )
    return esc
