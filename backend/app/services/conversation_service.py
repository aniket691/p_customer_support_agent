"""Tenant-scoped conversation service.

Every method takes the organization id (and, for portal calls, the customer
id) so cross-tenant reads and writes are impossible by construction. Write
methods flush but never commit; the API layer owns transaction boundaries so
a multi-step agent turn is committed atomically.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent import AgentRun
from app.models.conversation import (
    Conversation,
    ConversationFeedback,
    Customer,
    Message,
    SenderType,
)
from app.models.escalation import Escalation
from app.models.user import User
from app.schemas.message import (
    AdminConversationDetailEnvelope,
    AdminConversationListOut,
    AdminConversationOut,
    AgentTurnOut,
    EscalateResponse,
    FeedbackResponse,
    MessageOut,
    PortalConversationDetailEnvelope,
    PortalConversationListOut,
    PortalConversationOut,
    PortalEscalateRequest,
)
from app.services.agent_turn_service import AgentTurnService, build_history


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class ConversationService:
    """Service layer for conversations, messages, feedback, and escalations."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Customer identity bridge
    # ------------------------------------------------------------------

    async def get_or_create_customer(self, *, organization_id: UUID, user: User) -> Customer:
        """Map an authenticated user to a customer record inside one org.

        The portal currently authenticates business users. Until a dedicated
        customer JWT flow exists, each user gets one stable customer record per
        organization, keyed by ``external_id``.
        """
        external_id = f"user:{user.id}"
        stmt = select(Customer).where(
            Customer.organization_id == organization_id,
            or_(Customer.external_id == external_id, Customer.email == user.email),
        )
        result = await self.db.execute(stmt)
        customer = result.scalars().first()

        if customer is not None:
            if customer.external_id is None:
                customer.external_id = external_id
                await self.db.flush()
            return customer

        customer = Customer(
            organization_id=organization_id,
            external_id=external_id,
            email=user.email,
            name=user.full_name,
        )
        self.db.add(customer)
        await self.db.flush()
        return customer

    # ------------------------------------------------------------------
    # Conversations
    # ------------------------------------------------------------------

    async def create_conversation(
        self,
        *,
        organization_id: UUID,
        customer_id: UUID,
        subject: str | None = None,
        initial_message: str | None = None,
    ) -> PortalConversationOut:
        """Create a conversation, optionally seeded with a customer message."""
        conversation = Conversation(
            organization_id=organization_id,
            customer_id=customer_id,
            subject=subject,
            channel="portal",
            status="open",
            priority="normal",
        )
        self.db.add(conversation)
        await self.db.flush()

        last_message_at: datetime | None = None
        if initial_message and initial_message.strip():
            message = Message(
                organization_id=organization_id,
                conversation_id=conversation.id,
                sender_type=SenderType.CUSTOMER.value,
                sender_id=customer_id,
                content=initial_message.strip(),
                content_type="text",
                metadata_={},
            )
            self.db.add(message)
            await self.db.flush()
            last_message_at = message.created_at

        return self._conversation_out(conversation, last_message_at)

    async def list_conversations(
        self,
        *,
        organization_id: UUID,
        customer_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> PortalConversationListOut:
        """List one customer's conversations inside one organization."""
        total = (
            await self.db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(
                    Conversation.organization_id == organization_id,
                    Conversation.customer_id == customer_id,
                )
            )
        ).scalar() or 0

        result = await self.db.execute(
            select(Conversation)
            .where(
                Conversation.organization_id == organization_id,
                Conversation.customer_id == customer_id,
            )
            .order_by(Conversation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        conversations = list(result.scalars().all())
        last_messages = await self._last_message_times(
            organization_id, [c.id for c in conversations]
        )

        return PortalConversationListOut(
            items=[self._conversation_out(c, last_messages.get(c.id)) for c in conversations],
            total=int(total),
            limit=limit,
            offset=offset,
        )

    async def get_conversation(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        customer_id: UUID,
    ) -> Conversation | None:
        result = await self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
                Conversation.customer_id == customer_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_conversation_detail(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        customer_id: UUID,
    ) -> PortalConversationDetailEnvelope | None:
        """Return a conversation and its messages, scoped to the customer."""
        result = await self.db.execute(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
                Conversation.customer_id == customer_id,
            )
        )
        conversation = result.scalar_one_or_none()
        if conversation is None:
            return None

        messages = sorted(conversation.messages, key=lambda m: m.created_at)
        last_message_at = messages[-1].created_at if messages else None
        return PortalConversationDetailEnvelope(
            conversation=self._conversation_out(conversation, last_message_at),
            messages=[self.message_to_out(m) for m in messages],
        )

    async def list_org_conversations(
        self,
        *,
        organization_id: UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> PortalConversationListOut:
        """Admin listing across every customer in one organization."""
        total = (
            await self.db.execute(
                select(func.count())
                .select_from(Conversation)
                .where(Conversation.organization_id == organization_id)
            )
        ).scalar() or 0

        result = await self.db.execute(
            select(Conversation)
            .where(Conversation.organization_id == organization_id)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        conversations = list(result.scalars().all())
        last_messages = await self._last_message_times(
            organization_id, [c.id for c in conversations]
        )
        return PortalConversationListOut(
            items=[self._conversation_out(c, last_messages.get(c.id)) for c in conversations],
            total=int(total),
            limit=limit,
            offset=offset,
        )

    async def get_org_conversation(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
    ) -> Conversation | None:
        result = await self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_admin_conversations(
        self,
        *,
        organization_id: UUID,
        status: str | None = None,
        assigned_user_id: UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> AdminConversationListOut:
        """Inbox listing with customer identity, assignment, and a short preview."""
        filters = [Conversation.organization_id == organization_id]
        if status:
            filters.append(Conversation.status == status)
        if assigned_user_id is not None:
            filters.append(Conversation.assigned_user_id == assigned_user_id)

        total = (
            await self.db.execute(select(func.count()).select_from(Conversation).where(*filters))
        ).scalar() or 0

        result = await self.db.execute(
            select(Conversation, Customer)
            .join(Customer, Customer.id == Conversation.customer_id)
            .where(*filters)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        pairs = result.all()
        last_messages = await self._last_messages(
            organization_id, [conversation.id for conversation, _ in pairs]
        )
        return AdminConversationListOut(
            items=[
                self._admin_conversation_out(
                    conversation,
                    customer,
                    last_messages.get(conversation.id),
                )
                for conversation, customer in pairs
            ],
            total=int(total),
            limit=limit,
            offset=offset,
        )

    async def get_admin_conversation_detail(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
    ) -> AdminConversationDetailEnvelope | None:
        result = await self.db.execute(
            select(Conversation, Customer)
            .join(Customer, Customer.id == Conversation.customer_id)
            .options(selectinload(Conversation.messages))
            .where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
        row = result.one_or_none()
        if row is None:
            return None
        conversation, customer = row
        messages = sorted(conversation.messages, key=lambda m: m.created_at)
        last_message = messages[-1] if messages else None
        return AdminConversationDetailEnvelope(
            conversation=self._admin_conversation_out(conversation, customer, last_message),
            messages=[self.message_to_out(m) for m in messages],
        )

    async def update_conversation(
        self,
        *,
        conversation: Conversation,
        status: str | None = None,
        priority: str | None = None,
        assigned_user_id: UUID | None = None,
        update_assignee: bool = False,
    ) -> Conversation:
        """Apply staff-side ticket changes and keep resolution timestamps in sync."""
        if status is not None:
            conversation.status = status
            conversation.resolved_at = (
                datetime.now(UTC) if status in ("resolved", "closed") else None
            )
        if priority is not None:
            conversation.priority = priority
        if update_assignee:
            conversation.assigned_user_id = assigned_user_id
        await self.db.flush()
        return conversation

    # ------------------------------------------------------------------
    # Messages and agent turns
    # ------------------------------------------------------------------

    def message_to_out(self, message: Message) -> MessageOut:
        return MessageOut(
            id=str(message.id),
            conversation_id=str(message.conversation_id),
            sender_type=message.sender_type,
            sender_id=str(message.sender_id) if message.sender_id else None,
            content=message.content,
            content_type=message.content_type,
            citations=message.citations,
            metadata=message.metadata_ or {},
            created_at=_iso(message.created_at) or "",
        )

    async def create_message(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        sender_type: str,
        content: str,
        sender_id: UUID | None = None,
        metadata: dict | None = None,
        citations: list[dict] | None = None,
    ) -> Message:
        """Persist one message and return the ORM row."""
        message = Message(
            organization_id=organization_id,
            conversation_id=conversation_id,
            sender_type=sender_type,
            sender_id=sender_id,
            content=content,
            content_type="text",
            citations=citations or None,
            metadata_=metadata or {},
        )
        self.db.add(message)
        await self.db.flush()
        return message

    async def add_message(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        sender_type: str,
        content: str,
        sender_id: UUID | None = None,
    ) -> MessageOut:
        message = await self.create_message(
            conversation_id=conversation_id,
            organization_id=organization_id,
            sender_type=sender_type,
            content=content,
            sender_id=sender_id,
        )
        return self.message_to_out(message)

    async def list_message_models(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
    ) -> list[Message]:
        result = await self.db.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.organization_id == organization_id,
            )
            .order_by(Message.created_at.asc())
        )
        return list(result.scalars().all())

    async def list_messages(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MessageOut]:
        result = await self.db.execute(
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.organization_id == organization_id,
            )
            .order_by(Message.created_at.asc())
            .limit(limit)
            .offset(offset)
        )
        return [self.message_to_out(m) for m in result.scalars().all()]

    async def run_agent_turn(
        self,
        *,
        conversation: Conversation,
        customer_message: Message,
        agent: AgentTurnService,
    ) -> tuple[MessageOut, AgentTurnOut]:
        """Run the agent for an already-persisted customer message.

        The API commits the customer message before calling this method, so a
        provider failure never loses the customer's text. The triggering
        message is excluded from history because the workflow appends it.
        """
        history_rows = await self.list_message_models(
            conversation_id=conversation.id,
            organization_id=conversation.organization_id,
        )
        history = build_history(history_rows, exclude_message_id=customer_message.id)

        turn = await agent.run(customer_message.content, history=history)

        # Persist the execution trace before the reply so analytics and run
        # inspection share the same source of truth even if message writes fail.
        run_id = uuid4()
        self.db.add(
            AgentRun(
                id=run_id,
                organization_id=conversation.organization_id,
                conversation_id=conversation.id,
                trigger_message_id=customer_message.id,
                thread_id=(
                    f"org:{conversation.organization_id}:conv:{conversation.id}:run:{run_id}"
                ),
                status=turn.workflow_status,
                intent=turn.intent,
                goal=turn.goal,
                plan={"steps": list(turn.plan)},
                verification_result=turn.verification or None,
                confidence_score=turn.confidence,
                latency_ms=turn.latency_ms,
                completed_at=datetime.now(UTC),
            )
        )

        ai_message = await self.create_message(
            conversation_id=conversation.id,
            organization_id=conversation.organization_id,
            sender_type=SenderType.AI.value,
            content=turn.response,
            metadata=turn.as_summary(),
            citations=turn.citations,
        )

        conversation.detected_intent = turn.intent
        conversation.status = turn.conversation_status
        conversation.resolved_at = datetime.now(UTC) if turn.resolved else None

        await self.db.flush()

        return self.message_to_out(ai_message), AgentTurnOut(**turn.as_summary())

    # ------------------------------------------------------------------
    # Feedback, escalation, status
    # ------------------------------------------------------------------

    async def submit_feedback(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        customer_id: UUID,
        rating: int,
        resolved_issue: bool,
        comment: str | None = None,
    ) -> FeedbackResponse:
        """Create or update feedback for a resolved conversation."""
        result = await self.db.execute(
            select(ConversationFeedback).where(
                ConversationFeedback.conversation_id == conversation_id
            )
        )
        feedback = result.scalar_one_or_none()

        if feedback is None:
            feedback = ConversationFeedback(
                organization_id=organization_id,
                conversation_id=conversation_id,
                customer_id=customer_id,
                rating=rating,
                resolved_issue=resolved_issue,
                comment=comment,
            )
            self.db.add(feedback)
        else:
            feedback.rating = rating
            feedback.resolved_issue = resolved_issue
            feedback.comment = comment

        await self.db.flush()
        return FeedbackResponse(
            id=str(feedback.id),
            conversation_id=str(conversation_id),
            rating=rating,
            resolved_issue=resolved_issue,
            comment=comment,
            created_at=_iso(feedback.created_at) or datetime.now(UTC).isoformat(),
        )

    async def escalate_conversation(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        customer_id: UUID,
        request: PortalEscalateRequest,
    ) -> EscalateResponse:
        """Create a human escalation and flag the conversation."""
        reason = (request.reason or "customer_requested")[:40]
        escalation = Escalation(
            organization_id=organization_id,
            conversation_id=conversation_id,
            customer_id=customer_id,
            reason=reason,
            reason_detail=request.reason_detail or "Customer-initiated escalation",
            status="open",
        )
        self.db.add(escalation)
        await self.db.flush()

        result = await self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
                Conversation.customer_id == customer_id,
            )
        )
        conversation = result.scalar_one_or_none()
        if conversation is not None:
            conversation.status = "escalated"
            conversation.resolved_at = None
            await self.db.flush()

        return EscalateResponse(
            id=str(escalation.id),
            conversation_id=str(conversation_id),
            reason=reason,
            reason_detail=escalation.reason_detail or "",
            status=escalation.status,
            created_at=_iso(escalation.created_at) or datetime.now(UTC).isoformat(),
            assigned_to=None,
        )

    async def update_status(
        self,
        *,
        conversation_id: UUID,
        organization_id: UUID,
        status: str,
    ) -> None:
        result = await self.db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.organization_id == organization_id,
            )
        )
        conversation = result.scalar_one_or_none()
        if conversation is not None:
            conversation.status = status
            await self.db.flush()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _last_message_times(
        self,
        organization_id: UUID,
        conversation_ids: list[UUID],
    ) -> dict[UUID, datetime]:
        if not conversation_ids:
            return {}
        result = await self.db.execute(
            select(Message.conversation_id, func.max(Message.created_at))
            .where(
                Message.organization_id == organization_id,
                Message.conversation_id.in_(conversation_ids),
            )
            .group_by(Message.conversation_id)
        )
        return {row[0]: row[1] for row in result.all()}

    async def _last_messages(
        self,
        organization_id: UUID,
        conversation_ids: list[UUID],
    ) -> dict[UUID, Message]:
        """Return the newest message per conversation for inbox previews."""
        if not conversation_ids:
            return {}
        result = await self.db.execute(
            select(Message)
            .where(
                Message.organization_id == organization_id,
                Message.conversation_id.in_(conversation_ids),
            )
            .order_by(Message.created_at.desc())
        )
        latest: dict[UUID, Message] = {}
        for message in result.scalars().all():
            latest.setdefault(message.conversation_id, message)
        return latest

    @staticmethod
    def _admin_conversation_out(
        conversation: Conversation,
        customer: Customer | None,
        last_message: Message | None,
    ) -> AdminConversationOut:
        base = ConversationService._conversation_out(
            conversation,
            last_message.created_at if last_message is not None else None,
        )
        preview = None
        if last_message is not None:
            preview = " ".join(last_message.content.split())[:140]
        return AdminConversationOut(
            **base.model_dump(),
            customer_name=customer.name if customer is not None else None,
            customer_email=customer.email if customer is not None else None,
            assigned_user_id=(
                str(conversation.assigned_user_id) if conversation.assigned_user_id else None
            ),
            last_message_preview=preview,
        )

    @staticmethod
    def ticket_ref(conversation_id: UUID) -> str:
        """Human-readable ticket reference derived from the conversation id."""
        return f"TCK-{str(conversation_id).replace('-', '')[:8].upper()}"

    @staticmethod
    def _conversation_out(
        conversation: Conversation,
        last_message_at: datetime | None,
    ) -> PortalConversationOut:
        return PortalConversationOut(
            id=str(conversation.id),
            organization_id=str(conversation.organization_id),
            customer_id=str(conversation.customer_id),
            ticket_ref=ConversationService.ticket_ref(conversation.id),
            subject=conversation.subject,
            channel=conversation.channel,
            status=conversation.status,
            priority=conversation.priority,
            last_message_at=_iso(last_message_at),
            created_at=_iso(conversation.created_at) or "",
        )
