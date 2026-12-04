"""Customer portal and admin conversation endpoints.

Portal routes are scoped by public organization slug *and* the authenticated
user's membership, so a caller can never read another tenant's conversations.
Admin routes are scoped by organization id and the existing RBAC dependency.

Follows API_DESIGN.md v1 contracts.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.dependencies import LLMFactory, get_llm_factory
from app.ai.embeddings import get_embedding_provider
from app.core.config import Settings, get_settings
from app.core.dependencies import (
    OrgContext,
    OrgRole,
    get_org_context_by_slug,
    require_org_membership,
)
from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.audit_log import ActorType
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.message import (
    AdminConversationDetailEnvelope,
    AdminConversationListOut,
    ConversationTurnOut,
    ConversationUpdate,
    EscalateResponse,
    FeedbackOut,
    FeedbackResponse,
    MessageIn,
    MessageOut,
    PortalConversationDetailEnvelope,
    PortalConversationListOut,
    PortalConversationOut,
    PortalEscalateRequest,
    StartConversationRequest,
)
from app.services.agent_turn_service import AgentTurnService
from app.services.audit_service import AuditService
from app.services.conversation_service import ConversationService
from app.services.knowledge_service import KnowledgeService

portal_router = APIRouter(prefix="/portal/{org_slug}/conversations", tags=["portal"])
admin_router = APIRouter(prefix="/organizations/{org_id}/conversations", tags=["conversations"])

# Backwards-compatible alias for any importer that still uses `router`.
router = portal_router


def _not_found() -> AppError:
    return AppError(
        code="CONVERSATION_NOT_FOUND",
        message="Conversation not found.",
        status_code=404,
    )


# ---------------------------------------------------------------------------
# Portal Customer Endpoints
# ---------------------------------------------------------------------------


@portal_router.get("", response_model=PortalConversationListOut)
async def list_conversations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationListOut:
    """List the authenticated customer's conversations in this organization."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    await db.commit()
    return await service.list_conversations(
        organization_id=ctx.organization.id,
        customer_id=customer.id,
        limit=limit,
        offset=offset,
    )


@portal_router.post(
    "",
    response_model=PortalConversationOut,
    status_code=status.HTTP_201_CREATED,
)
async def start_conversation(
    body: StartConversationRequest,
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationOut:
    """Open a new support conversation for the authenticated customer."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    conversation = await service.create_conversation(
        organization_id=ctx.organization.id,
        customer_id=customer.id,
        subject=body.subject,
        initial_message=body.initial_message,
    )
    await db.commit()
    return conversation


@portal_router.get("/{conv_id}", response_model=PortalConversationDetailEnvelope)
async def get_conversation(
    conv_id: UUID,
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationDetailEnvelope:
    """Get one conversation with its full message history."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    detail = await service.get_conversation_detail(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
    )
    if detail is None:
        raise _not_found()
    return detail


@portal_router.post(
    "/{conv_id}/messages",
    response_model=ConversationTurnOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conv_id: UUID,
    body: MessageIn,
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    llm_factory: LLMFactory = Depends(get_llm_factory),
) -> ConversationTurnOut:
    """Persist the customer message, run the agent, and return both messages."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
    )
    if conversation is None:
        raise _not_found()

    customer_message = await service.create_message(
        conversation_id=conversation.id,
        organization_id=conversation.organization_id,
        sender_type="customer",
        sender_id=customer.id,
        content=body.content,
    )
    # Commit before the LLM call so the customer's text survives provider errors.
    await db.commit()

    async def retrieve(query: str) -> list[dict]:
        """Retrieve tenant knowledge for the current message.

        The provider is built lazily and the workflow treats retrieval errors as
        "no context", so a misconfigured embedding backend never blocks a turn.
        """
        knowledge = KnowledgeService(
            db,
            get_embedding_provider(settings),
            chunk_size=settings.chunk_size_chars,
            chunk_overlap=settings.chunk_overlap_chars,
        )
        return await knowledge.search(
            organization_id=ctx.organization.id,
            query=query,
            top_k=settings.rag_top_k,
            candidate_k=settings.rag_candidate_k,
            min_score=settings.rag_min_score,
        )

    try:
        agent = AgentTurnService(
            llm_factory(),
            llm_model=settings.llm_default_model,
            system_prompt=None,
            retriever=retrieve,
        )
        ai_message, agent_run = await service.run_agent_turn(
            conversation=conversation,
            customer_message=customer_message,
            agent=agent,
        )
        await db.commit()
    except (RuntimeError, ValueError) as exc:
        await db.rollback()
        raise AppError(
            code="AGENT_TURN_FAILED",
            message="The AI agent could not complete this turn. Please retry.",
            status_code=502,
            details={"reason": str(exc)[:500]},
        ) from exc

    return ConversationTurnOut(
        customer_message=service.message_to_out(customer_message),
        ai_message=ai_message,
        agent_run=agent_run,
    )


@portal_router.post("/{conv_id}/escalate", response_model=EscalateResponse)
async def customer_escalate(
    conv_id: UUID,
    body: PortalEscalateRequest,
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
) -> EscalateResponse:
    """Escalate a conversation to a human agent."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
    )
    if conversation is None:
        raise _not_found()

    escalation = await service.escalate_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
        request=body,
    )
    await db.commit()
    return escalation


@portal_router.post(
    "/{conv_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_feedback(
    conv_id: UUID,
    body: FeedbackOut,
    ctx: OrgContext = Depends(get_org_context_by_slug),
    db: AsyncSession = Depends(get_db_session),
) -> FeedbackResponse:
    """Submit post-resolution feedback for a conversation."""
    service = ConversationService(db)
    customer = await service.get_or_create_customer(
        organization_id=ctx.organization.id, user=ctx.user
    )
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
    )
    if conversation is None:
        raise _not_found()

    feedback = await service.submit_feedback(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=customer.id,
        rating=body.rating,
        resolved_issue=body.resolved_issue,
        comment=body.comment,
    )
    await db.commit()
    return feedback


# ---------------------------------------------------------------------------
# Admin Conversation Endpoints (RBAC-scoped by organization id)
# ---------------------------------------------------------------------------


@admin_router.get("", response_model=AdminConversationListOut)
async def admin_list_conversations(
    status_filter: str | None = Query(default=None, alias="status"),
    assigned_to_me: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> AdminConversationListOut:
    """List every ticket in an organization (staff inbox)."""
    return await ConversationService(db).list_admin_conversations(
        organization_id=ctx.organization.id,
        status=status_filter,
        assigned_user_id=ctx.user.id if assigned_to_me else None,
        limit=limit,
        offset=offset,
    )


@admin_router.get("/{conv_id}", response_model=AdminConversationDetailEnvelope)
async def admin_get_conversation(
    conv_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> AdminConversationDetailEnvelope:
    """Return one ticket with customer identity and full history."""
    detail = await ConversationService(db).get_admin_conversation_detail(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
    )
    if detail is None:
        raise _not_found()
    return detail


@admin_router.patch("/{conv_id}", response_model=AdminConversationDetailEnvelope)
async def admin_update_conversation(
    conv_id: UUID,
    body: ConversationUpdate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
) -> AdminConversationDetailEnvelope:
    """Resolve, reopen, prioritize, or assign a ticket."""
    service = ConversationService(db)
    conversation = await service.get_org_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
    )
    if conversation is None:
        raise _not_found()

    update_assignee = "assigned_user_id" in body.model_fields_set
    if body.assigned_user_id is not None:
        membership = await OrganizationRepository(db).get_membership(
            organization_id=ctx.organization.id,
            user_id=body.assigned_user_id,
        )
        if membership is None:
            raise AppError(
                code="INVALID_ASSIGNEE",
                message="The assignee is not a member of this organization.",
                status_code=422,
            )

    await service.update_conversation(
        conversation=conversation,
        status=body.status,
        priority=body.priority,
        assigned_user_id=body.assigned_user_id,
        update_assignee=update_assignee,
    )
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="conversation.updated",
        resource_type="conversation",
        resource_id=conversation.id,
        details={
            "status": body.status,
            "priority": body.priority,
            "assigned_user_id": (str(body.assigned_user_id) if body.assigned_user_id else None),
        },
    )
    await db.commit()

    detail = await service.get_admin_conversation_detail(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
    )
    if detail is None:
        raise _not_found()
    return detail


@admin_router.get("/{conv_id}/messages", response_model=list[MessageOut])
async def admin_list_messages(
    conv_id: UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[MessageOut]:
    """List all messages in a conversation (admin view)."""
    service = ConversationService(db)
    conversation = await service.get_org_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
    )
    if conversation is None:
        raise _not_found()
    return await service.list_messages(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        limit=limit,
        offset=offset,
    )


@admin_router.post(
    "/{conv_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def admin_send_human_reply(
    conv_id: UUID,
    body: MessageIn,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
) -> MessageOut:
    """Human agent replies in a conversation."""
    service = ConversationService(db)
    conversation = await service.get_org_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
    )
    if conversation is None:
        raise _not_found()

    message = await service.add_message(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        sender_type="human_agent",
        content=body.content,
        sender_id=ctx.user.id,
    )
    # A human reply takes the ticket over: the AI stays silent until it is
    # explicitly reopened for automation.
    conversation.status = "escalated"
    conversation.resolved_at = None
    if conversation.assigned_user_id is None:
        conversation.assigned_user_id = ctx.user.id
    await db.flush()
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="conversation.human_reply",
        resource_type="conversation",
        resource_id=conversation.id,
        details={"message_id": message.id},
    )
    await db.commit()
    return message
