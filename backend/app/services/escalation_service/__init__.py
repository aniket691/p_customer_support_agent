"""Escalation service for managing conversation escalations to human agents.

Handles creation, assignment, resolution, and tracking of escalations.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.escalation import Escalation
from app.schemas.message import EscalateResponse


class EscalationService:
    """Service layer for escalation management."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_escalation(
        self,
        conversation_id: UUID,
        customer_id: UUID,
        reason: str,
        reason_detail: str | None = None,
    ) -> EscalateResponse:
        """Create a new escalation record for a conversation."""
        from uuid import uuid4

        esc_id = uuid4()

        # Look up organization from conversation
        from app.models.conversation import Conversation

        conv_result = await self.db.execute(
            select(Conversation.organization_id).where(Conversation.id == conversation_id)
        )
        organization_id = conv_result.scalar()

        await self.db.execute(
            insert(Escalation).values(
                id=esc_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                customer_id=customer_id,
                reason=reason,
                reason_detail=reason_detail or "Customer-initiated escalation",
                status="open",
                created_at=datetime.now(UTC),
            )
        )

        return EscalateResponse(
            id=str(esc_id),
            conversation_id=str(conversation_id),
            reason=reason,
            reason_detail=reason_detail or "Customer-initiated escalation",
            status="open",
            created_at=datetime.now(UTC).isoformat(),
            assigned_to=None,
        )

    async def get_escalation(self, escalation_id: UUID) -> EscalateResponse | None:
        """Get an escalation by ID."""
        result = await self.db.execute(select(Escalation).where(Escalation.id == escalation_id))
        esc = result.scalar_one_or_none()

        if esc is None:
            return None

        return EscalateResponse(
            id=str(esc.id),
            conversation_id=str(esc.conversation_id),
            reason=esc.reason,
            reason_detail=esc.reason_detail,
            status=esc.status,
            created_at=esc.created_at.isoformat()
            if hasattr(esc.created_at, "isoformat")
            else str(esc.created_at),
            assigned_to=str(esc.assigned_to) if esc.assigned_to else None,
        )

    async def update_escalation(
        self,
        escalation_id: UUID,
        status: str,
        assigned_to: UUID | None = None,
        resolution_notes: str | None = None,
    ) -> EscalateResponse:
        """Update an escalation's status and assignment."""
        await self.db.execute(
            update(Escalation)
            .where(Escalation.id == escalation_id)
            .values(
                status=status,
                assigned_to=assigned_to,
                resolution_notes=resolution_notes,
                updated_at=datetime.now(UTC),
            )
        )

        # Refresh and return
        result = await self.db.execute(select(Escalation).where(Escalation.id == escalation_id))
        esc = result.scalar_one()

        return EscalateResponse(
            id=str(esc.id),
            conversation_id=str(esc.conversation_id),
            reason=esc.reason,
            reason_detail=esc.reason_detail,
            status=esc.status,
            created_at=esc.created_at.isoformat()
            if hasattr(esc.created_at, "isoformat")
            else str(esc.created_at),
            assigned_to=str(esc.assigned_to) if esc.assigned_to else None,
        )
