from typing import Any
from uuid import UUID

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.conversation import (
    ContentType,
    Conversation,
    ConversationChannel,
    ConversationFeedback,
    ConversationPriority,
    ConversationStatus,
    Message,
    SenderType,
)


class ConversationRepository:
    """Tenant-scoped data access for conversations, messages, and feedback."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_conversation(
        self,
        *,
        organization_id: UUID,
        customer_id: UUID,
        subject: str | None = None,
        channel: ConversationChannel = ConversationChannel.PORTAL,
        priority: ConversationPriority = ConversationPriority.NORMAL,
    ) -> Conversation:
        conv = Conversation(
            organization_id=organization_id,
            customer_id=customer_id,
            subject=subject.strip() if subject else None,
            channel=channel.value,
            status=ConversationStatus.OPEN.value,
            priority=priority.value,
        )
        self.session.add(conv)
        await self.session.flush()
        return conv

    async def get_for_org(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID,
        include_details: bool = False,
    ) -> Conversation | None:
        stmt = select(Conversation).where(
            Conversation.organization_id == organization_id,
            Conversation.id == conversation_id,
        )
        if include_details:
            stmt = stmt.options(
                selectinload(Conversation.customer),
                selectinload(Conversation.feedback),
            )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_for_customer(
        self,
        *,
        organization_id: UUID,
        customer_id: UUID,
        conversation_id: UUID,
    ) -> Conversation | None:
        stmt = (
            select(Conversation)
            .where(
                Conversation.organization_id == organization_id,
                Conversation.customer_id == customer_id,
                Conversation.id == conversation_id,
            )
            .options(selectinload(Conversation.feedback))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        *,
        organization_id: UUID,
        status: str | None = None,
        priority: str | None = None,
        assigned_user_id: UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        filters = [Conversation.organization_id == organization_id]
        if status:
            filters.append(Conversation.status == status)
        if priority:
            filters.append(Conversation.priority == priority)
        if assigned_user_id:
            filters.append(Conversation.assigned_user_id == assigned_user_id)

        count_stmt = select(func.count(Conversation.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(Conversation)
            .where(*filters)
            .options(selectinload(Conversation.customer), selectinload(Conversation.feedback))
            .order_by(desc(Conversation.updated_at))
            .limit(limit)
            .offset(offset)
        )
        items = list((await self.session.execute(stmt)).scalars().all())
        return items, total

    async def list_for_customer(
        self,
        *,
        organization_id: UUID,
        customer_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Conversation], int]:
        filters = [
            Conversation.organization_id == organization_id,
            Conversation.customer_id == customer_id,
        ]
        count_stmt = select(func.count(Conversation.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(Conversation)
            .where(*filters)
            .options(selectinload(Conversation.feedback))
            .order_by(desc(Conversation.updated_at))
            .limit(limit)
            .offset(offset)
        )
        items = list((await self.session.execute(stmt)).scalars().all())
        return items, total

    async def create_message(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID,
        sender_type: SenderType,
        sender_id: UUID | None,
        content: str,
        content_type: ContentType = ContentType.TEXT,
        citations: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Message:
        msg = Message(
            organization_id=organization_id,
            conversation_id=conversation_id,
            sender_type=sender_type.value,
            sender_id=sender_id,
            content=content,
            content_type=content_type.value,
            citations=citations,
            metadata_=metadata or {},
        )
        self.session.add(msg)
        await self.session.flush()
        return msg

    async def list_messages(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Message], int]:
        filters = [
            Message.organization_id == organization_id,
            Message.conversation_id == conversation_id,
        ]
        count_stmt = select(func.count(Message.id)).where(*filters)
        total = int((await self.session.execute(count_stmt)).scalar_one() or 0)

        stmt = (
            select(Message)
            .where(*filters)
            .order_by(Message.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self.session.execute(stmt)).scalars().all())
        return items, total

    async def get_feedback(
        self, *, organization_id: UUID, conversation_id: UUID
    ) -> ConversationFeedback | None:
        stmt = select(ConversationFeedback).where(
            ConversationFeedback.organization_id == organization_id,
            ConversationFeedback.conversation_id == conversation_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_feedback(
        self,
        *,
        organization_id: UUID,
        conversation_id: UUID,
        customer_id: UUID,
        rating: int,
        resolved_issue: bool,
        comment: str | None = None,
    ) -> ConversationFeedback:
        fb = ConversationFeedback(
            organization_id=organization_id,
            conversation_id=conversation_id,
            customer_id=customer_id,
            rating=rating,
            resolved_issue=resolved_issue,
            comment=comment.strip() if comment else None,
        )
        self.session.add(fb)
        await self.session.flush()
        return fb
