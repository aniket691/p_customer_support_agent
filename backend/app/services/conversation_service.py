"""Conversation service for managing support conversations and messages.

Handles CRUD operations for conversations, messages, feedback, and agent runs.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.conversation import Conversation, Message
from app.models.escalation import Escalation
from app.schemas.message import (
    EscalateResponse,
    FeedbackResponse,
    MessageOut,
    PortalConversationDetailOut,
    PortalConversationOut,
)


class ConversationService:
    """Service layer for conversation management."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_conversation(
        self,
        customer_id: UUID,
        organization_id: UUID,
        subject: str | None = None,
        initial_message: str | None = None,
    ) -> PortalConversationOut:
        """Create a new conversation for a customer."""
        conv_id = uuid4()

        # Insert conversation
        await self.db.execute(
            insert(Conversation).values(
                id=conv_id,
                organization_id=organization_id,
                customer_id=customer_id,
                subject=subject,
                status="open",
                priority="normal",
                channel="portal",
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        # Insert initial message if provided
        if initial_message:
            await self.db.execute(
                insert(Message).values(
                    id=uuid4(),
                    conversation_id=conv_id,
                    sender_type="system",
                    content=initial_message or "Welcome to AegisSupport. How can I help you today?",
                    content_type="text",
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )

        # Load conversation with first message
        result = await self.db.execute(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == conv_id)
        )
        conv = result.scalar_one()

        return PortalConversationOut(
            id=str(conv.id),
            organization_id=str(conv.organization_id),
            customer_id=str(conv.customer_id),
            subject=conv.subject,
            channel=conv.channel,
            status=conv.status,
            priority=conv.priority,
            last_message_at=None,
            created_at=conv.created_at.isoformat()
            if hasattr(conv.created_at, "isoformat")
            else str(conv.created_at),
        )

    async def list_conversations(
        self,
        customer_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        """List conversations for a customer with pagination."""
        # Count total
        count_result = await self.db.execute(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.customer_id == customer_id)
        )
        total = count_result.scalar() or 0

        # List conversations
        result = await self.db.execute(
            select(Conversation)
            .where(Conversation.customer_id == customer_id)
            .order_by(Conversation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        conversations = result.scalars().all()

        return {
            "items": conversations,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    async def get_conversation_detail(
        self,
        conversation_id: UUID,
        user_id: UUID,
    ) -> PortalConversationDetailOut:
        """Get conversation detail with full message history."""
        # Load conversation with messages and agent runs
        result = await self.db.execute(
            select(Conversation)
            .options(
                selectinload(Conversation.messages),
                selectinload(Conversation.agent_runs),
            )
            .where(Conversation.id == conversation_id)
        )
        conv = result.scalar_one_or_none()

        if conv is None:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Conversation not found")

        # Map messages to schemas
        messages = [
            MessageOut(
                id=str(m.id),
                conversation_id=str(m.conversation_id),
                sender_type=m.sender_type,
                sender_id=str(m.sender_id) if m.sender_id else None,
                content=m.content,
                content_type=m.content_type,
                citations=m.citations,
                metadata=m.metadata,
                created_at=m.created_at.isoformat()
                if hasattr(m.created_at, "isoformat")
                else str(m.created_at),
            )
            for m in conv.messages
        ]

        return PortalConversationDetailOut(
            id=str(conv.id),
            organization_id=str(conv.organization_id),
            customer_id=str(conv.customer_id),
            subject=conv.subject,
            channel=conv.channel,
            status=conv.status,
            priority=conv.priority,
            last_message_at=None,
            created_at=conv.created_at.isoformat()
            if hasattr(conv.created_at, "isoformat")
            else str(conv.created_at),
            messages=messages,
            agent_run=None,
        )

    async def add_message(
        self,
        conversation_id: UUID,
        sender_type: str,
        content: str,
        sender_id: UUID | None = None,
    ) -> MessageOut:
        """Add a message to a conversation."""
        msg_id = uuid4()
        await self.db.execute(
            insert(Message).values(
                id=msg_id,
                conversation_id=conversation_id,
                sender_type=sender_type,
                sender_id=sender_id,
                content=content,
                content_type="text",
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        return MessageOut(
            id=str(msg_id),
            conversation_id=str(conversation_id),
            sender_type=sender_type,
            sender_id=str(sender_id) if sender_id else None,
            content=content,
            content_type="text",
            citations=None,
            metadata={},
            created_at=datetime.now(UTC).isoformat(),
        )

    async def list_messages(
        self,
        conversation_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MessageOut]:
        """List all messages in a conversation."""
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        messages = result.scalars().all()

        return [
            MessageOut(
                id=str(m.id),
                conversation_id=str(m.conversation_id),
                sender_type=m.sender_type,
                sender_id=str(m.sender_id) if m.sender_id else None,
                content=m.content,
                content_type=m.content_type,
                citations=m.citations,
                metadata=m.metadata,
                created_at=m.created_at.isoformat()
                if hasattr(m.created_at, "isoformat")
                else str(m.created_at),
            )
            for m in messages
        ]

    async def update_status(
        self,
        conversation_id: UUID,
        status: str,
    ) -> None:
        """Update conversation status."""
        await self.db.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(status=status, updated_at=datetime.now(UTC))
        )

    async def submit_feedback(
        self,
        conversation_id: UUID,
        customer_id: UUID,
        rating: int,
        resolved_issue: bool,
        comment: str | None = None,
    ) -> FeedbackResponse:
        """Submit post-resolution feedback."""
        from app.models.conversation import ConversationFeedback

        # Check if feedback already exists
        result = await self.db.execute(
            select(ConversationFeedback).where(
                ConversationFeedback.conversation_id == conversation_id
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing
            await self.db.execute(
                update(ConversationFeedback)
                .where(ConversationFeedback.id == existing.id)
                .values(
                    rating=rating,
                    resolved_issue=resolved_issue,
                    comment=comment,
                    created_at=datetime.now(UTC),
                )
            )
        else:
            # Create new
            await self.db.execute(
                insert(ConversationFeedback).values(
                    id=uuid4(),
                    conversation_id=conversation_id,
                    customer_id=customer_id,
                    rating=rating,
                    resolved_issue=resolved_issue,
                    comment=comment,
                    created_at=datetime.now(UTC),
                )
            )

        return FeedbackResponse(
            id=str(uuid4()),
            conversation_id=str(conversation_id),
            rating=rating,
            resolved_issue=resolved_issue,
            comment=comment,
            created_at=datetime.now(UTC).isoformat(),
        )

    async def escalate_conversation(
        self,
        conversation_id: UUID,
        customer_id: UUID,
        reason: str,
    ) -> EscalateResponse:
        """Escalate a conversation to human agent."""

        esc_id = uuid4()
        # Look up organization from conversation
        org_result = await self.db.execute(
            select(Conversation.organization_id).where(Conversation.id == conversation_id)
        )
        organization_id = org_result.scalar() or UUID("00000000-0000-0000-0000-000000000000")

        await self.db.execute(
            insert(Escalation).values(
                id=esc_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                customer_id=customer_id,
                reason=reason,
                reason_detail="Customer-initiated escalation",
                status="open",
                created_at=datetime.now(UTC),
            )
        )

        return EscalateResponse(
            id=str(esc_id),
            conversation_id=str(conversation_id),
            reason=reason,
            reason_detail="Customer-initiated escalation",
            status="open",
            created_at=datetime.now(UTC).isoformat(),
            assigned_to=None,
        )
