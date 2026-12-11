"""Escalation service for conversation handoff to human agents.

Every operation is organization-scoped: an escalation can only be read or
mutated by a caller that presents the owning organization. Escalations are
created from the conversation record so the customer id can never be spoofed
by the request body.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.conversation import Conversation
from app.models.escalation import Escalation
from app.models.organization import OrgMembership
from app.schemas.message import EscalationOut

_OPEN_STATUSES = ("open", "assigned", "in_progress")


def _iso(value: datetime | None) -> str:
    if value is None:
        return datetime.now(UTC).isoformat()
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _to_out(escalation: Escalation) -> EscalationOut:
    return EscalationOut(
        id=str(escalation.id),
        conversation_id=str(escalation.conversation_id),
        reason=escalation.reason,
        reason_detail=escalation.reason_detail or "",
        status=escalation.status,
        created_at=_iso(escalation.created_at),
        assigned_to=str(escalation.assigned_to) if escalation.assigned_to else None,
    )


def _not_found() -> AppError:
    return AppError(
        code="ESCALATION_NOT_FOUND",
        message="Escalation not found.",
        status_code=404,
    )


class EscalationService:
    """Service layer for escalation management."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_escalation(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID,
        reason: str,
        reason_detail: str | None = None,
    ) -> EscalationOut:
        """Create an escalation for a conversation owned by the organization."""
        conversation = await self.db.get(Conversation, conversation_id)
        if conversation is None or conversation.organization_id != organization_id:
            raise AppError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found.",
                status_code=404,
            )

        existing = await self.db.execute(
            select(Escalation).where(
                Escalation.organization_id == organization_id,
                Escalation.conversation_id == conversation_id,
                Escalation.status.in_(_OPEN_STATUSES),
            )
        )
        escalation = existing.scalars().first()
        if escalation is not None:
            return _to_out(escalation)

        escalation = Escalation(
            organization_id=organization_id,
            conversation_id=conversation_id,
            customer_id=conversation.customer_id,
            reason=(reason or "customer_requested")[:40],
            reason_detail=reason_detail or "Customer-initiated escalation",
            status="open",
        )
        self.db.add(escalation)
        conversation.status = "escalated"
        conversation.resolved_at = None
        await self.db.flush()
        return _to_out(escalation)

    async def list_escalations(
        self,
        *,
        organization_id: UUID,
        status: str | None = None,
    ) -> list[EscalationOut]:
        stmt = select(Escalation).where(Escalation.organization_id == organization_id)
        if status:
            stmt = stmt.where(Escalation.status == status)
        stmt = stmt.order_by(Escalation.created_at.desc())
        result = await self.db.execute(stmt)
        return [_to_out(item) for item in result.scalars().all()]

    async def get_escalation(
        self,
        *,
        organization_id: UUID,
        escalation_id: UUID,
    ) -> EscalationOut | None:
        result = await self.db.execute(
            select(Escalation).where(
                Escalation.id == escalation_id,
                Escalation.organization_id == organization_id,
            )
        )
        escalation = result.scalar_one_or_none()
        return _to_out(escalation) if escalation is not None else None

    async def assign_escalation(
        self,
        *,
        organization_id: UUID,
        escalation_id: UUID,
        assigned_to: UUID | None,
    ) -> EscalationOut:
        escalation = await self._get_owned(
            organization_id=organization_id, escalation_id=escalation_id
        )
        if assigned_to is not None:
            membership = await self.db.execute(
                select(OrgMembership.id).where(
                    OrgMembership.organization_id == organization_id,
                    OrgMembership.user_id == assigned_to,
                )
            )
            if membership.scalar_one_or_none() is None:
                raise AppError(
                    code="ASSIGNEE_NOT_IN_ORG",
                    message="Assignee is not a member of this organization.",
                    status_code=400,
                )
        escalation.assigned_to = assigned_to
        escalation.status = "assigned" if assigned_to else "open"
        await self.db.flush()
        return _to_out(escalation)

    async def resolve_escalation(
        self,
        *,
        organization_id: UUID,
        escalation_id: UUID,
        resolved_by: UUID | None,
        resolution_notes: str | None,
    ) -> EscalationOut:
        escalation = await self._get_owned(
            organization_id=organization_id, escalation_id=escalation_id
        )
        escalation.status = "resolved"
        escalation.resolved_by = resolved_by
        escalation.resolution_notes = resolution_notes
        await self.db.flush()
        return _to_out(escalation)

    async def _get_owned(self, *, organization_id: UUID, escalation_id: UUID) -> Escalation:
        result = await self.db.execute(
            select(Escalation).where(
                Escalation.id == escalation_id,
                Escalation.organization_id == organization_id,
            )
        )
        escalation = result.scalar_one_or_none()
        if escalation is None:
            raise _not_found()
        return escalation
