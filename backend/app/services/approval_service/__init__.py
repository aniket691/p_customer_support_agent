"""Approval service for human-in-the-loop tool execution.

Approval requests are always tenant-scoped. A request moves through
`pending -> approved | rejected | expired`, and the linked tool execution
moves with it. Approval never executes a tool by itself; the API calls the
deterministic executor after the decision is persisted.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.approval_request import ApprovalRequest
from app.models.tool import Tool
from app.models.tool_execution import ToolExecution, ToolExecutionStatus

_APPROVAL_TTL = timedelta(hours=24)


def _mask(value: Any) -> Any:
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
                masked[key] = _mask(item)
        return masked
    if isinstance(value, list):
        return [_mask(item) for item in value]
    return value


def _as_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class ApprovalService:
    """Create, list, and resolve approval requests."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_approval_request(
        self,
        *,
        tool_execution_id: UUID,
        conversation_id: UUID | None,
        agent_run_id: UUID | None,
        tool_slug: str,
        input_payload: dict[str, Any],
        organization_id: UUID,
        risk_level: str,
        required_permission: str,
        reason: str | None = None,
    ) -> dict[str, Any]:
        """Persist a pending approval request for a gated tool execution."""
        now = datetime.now(UTC)
        request = ApprovalRequest(
            organization_id=organization_id,
            conversation_id=conversation_id,
            agent_run_id=agent_run_id,
            tool_execution_id=tool_execution_id,
            requested_action=f"Execute tool '{tool_slug}'",
            reason=reason or f"Tool '{tool_slug}' requires human approval.",
            risk_level=risk_level,
            payload_preview=_mask(input_payload),
            status="pending",
            expires_at=now + _APPROVAL_TTL,
            created_at=now,
        )
        self.db.add(request)
        await self.db.flush()
        return self._serialize(request, tool_slug=tool_slug)

    async def list_approvals(
        self,
        *,
        organization_id: UUID,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(ApprovalRequest, Tool)
            .outerjoin(
                ToolExecution,
                ApprovalRequest.tool_execution_id == ToolExecution.id,
            )
            .outerjoin(Tool, ToolExecution.tool_id == Tool.id)
            .where(ApprovalRequest.organization_id == organization_id)
            .order_by(ApprovalRequest.created_at.desc())
        )
        if status:
            stmt = stmt.where(ApprovalRequest.status == status)
        rows = (await self.db.execute(stmt)).all()
        return [self._serialize(request, tool=tool) for request, tool in rows]

    async def get_approval(
        self,
        *,
        approval_id: UUID,
        organization_id: UUID,
    ) -> dict[str, Any] | None:
        row = (
            await self.db.execute(
                select(ApprovalRequest, Tool)
                .outerjoin(
                    ToolExecution,
                    ApprovalRequest.tool_execution_id == ToolExecution.id,
                )
                .outerjoin(Tool, ToolExecution.tool_id == Tool.id)
                .where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.organization_id == organization_id,
                )
            )
        ).first()
        if row is None:
            return None
        request, tool = row
        return self._serialize(request, tool=tool)

    async def approve_approval(
        self,
        *,
        approval_id: UUID,
        organization_id: UUID,
        reviewer_id: UUID,
        note: str | None = None,
    ) -> dict[str, Any]:
        request = await self._get_pending(approval_id, organization_id)
        now = datetime.now(UTC)
        request.status = "approved"
        request.reviewed_by = reviewer_id
        request.reviewed_at = now
        request.review_note = note
        await self._set_execution_status(request, ToolExecutionStatus.APPROVED.value)
        await self.db.flush()
        return self._serialize(request)

    async def reject_approval(
        self,
        *,
        approval_id: UUID,
        organization_id: UUID,
        reviewer_id: UUID,
        note: str | None = None,
    ) -> dict[str, Any]:
        request = await self._get_pending(approval_id, organization_id)
        now = datetime.now(UTC)
        request.status = "rejected"
        request.reviewed_by = reviewer_id
        request.reviewed_at = now
        request.review_note = note
        await self._set_execution_status(request, ToolExecutionStatus.REJECTED.value)
        await self.db.flush()
        return self._serialize(request)

    async def expire_stale(self, *, organization_id: UUID | None = None) -> int:
        """Expire pending approvals whose TTL has passed."""
        stmt = select(ApprovalRequest).where(ApprovalRequest.status == "pending")
        if organization_id is not None:
            stmt = stmt.where(ApprovalRequest.organization_id == organization_id)
        requests = list((await self.db.execute(stmt)).scalars().all())
        now = datetime.now(UTC)
        expired = 0
        for request in requests:
            expires_at = _as_aware(request.expires_at)
            if expires_at is not None and expires_at < now:
                request.status = "expired"
                await self._set_execution_status(request, ToolExecutionStatus.REJECTED.value)
                expired += 1
        if expired:
            await self.db.flush()
        return expired

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _get_pending(self, approval_id: UUID, organization_id: UUID) -> ApprovalRequest:
        request = (
            await self.db.execute(
                select(ApprovalRequest).where(
                    ApprovalRequest.id == approval_id,
                    ApprovalRequest.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if request is None:
            raise AppError(
                code="APPROVAL_NOT_FOUND",
                message="Approval request not found.",
                status_code=404,
            )
        if request.status != "pending":
            raise AppError(
                code="APPROVAL_ALREADY_RESOLVED",
                message=f"Approval request is already {request.status}.",
                status_code=409,
            )
        expires_at = _as_aware(request.expires_at)
        if expires_at is not None and expires_at < datetime.now(UTC):
            request.status = "expired"
            await self._set_execution_status(request, ToolExecutionStatus.REJECTED.value)
            await self.db.flush()
            raise AppError(
                code="APPROVAL_EXPIRED",
                message="Approval request has expired.",
                status_code=409,
            )
        return request

    async def _set_execution_status(self, request: ApprovalRequest, status: str) -> None:
        if request.tool_execution_id is None:
            return
        execution = await self.db.get(ToolExecution, request.tool_execution_id)
        if execution is not None:
            execution.status = status

    @staticmethod
    def _serialize(
        request: ApprovalRequest,
        *,
        tool: Tool | None = None,
        tool_slug: str | None = None,
    ) -> dict[str, Any]:
        return {
            "approval_id": str(request.id),
            "status": request.status,
            "tool_slug": tool.slug if tool is not None else (tool_slug or "unknown"),
            "risk_level": request.risk_level,
            "payload_preview": request.payload_preview or {},
            "created_at": request.created_at.isoformat(),
            "reviewed_by": str(request.reviewed_by) if request.reviewed_by else None,
            "review_note": request.review_note,
            "reviewed_at": request.reviewed_at.isoformat() if request.reviewed_at else None,
            "conversation_id": str(request.conversation_id) if request.conversation_id else None,
            "agent_run_id": str(request.agent_run_id) if request.agent_run_id else None,
            "tool_execution_id": (
                str(request.tool_execution_id) if request.tool_execution_id else None
            ),
            "expires_at": request.expires_at.isoformat() if request.expires_at else None,
        }
