"""Consumer support portal API.

Everything under ``/support/{org_slug}`` is scoped to one organization and
authenticated with a customer JWT. Staff tokens cannot be used here, and a
customer token is rejected if its ``org_id`` claim does not match the slug.

Ticket = conversation. Customers can open tickets, chat with the AI agent,
escalate to a human, and leave feedback. Once a ticket is escalated the agent
stays silent so a human can take over without the bot talking over them.
"""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.dependencies import LLMFactory, get_llm_factory
from app.ai.embeddings import get_embedding_provider
from app.core.config import Settings, get_settings
from app.core.dependencies import CustomerContext, get_customer_context
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limit
from app.db.session import get_db_session
from app.models.conversation import Conversation, Message
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.message import (
    AgentTurnOut,
    ConversationTurnOut,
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
from app.schemas.support import (
    CustomerAuthResponse,
    CustomerLoginRequest,
    CustomerMeOut,
    CustomerOut,
    CustomerRegisterRequest,
    SupportOrgOut,
)
from app.services.agent_turn_service import AgentTurnService
from app.services.conversation_service import ConversationService
from app.services.customer_auth_service import CustomerAuthService
from app.services.knowledge_service import KnowledgeService

router = APIRouter(prefix="/support/{org_slug}", tags=["support"])

logger = logging.getLogger(__name__)

_AI_PAUSED_STATUSES = {"escalated"}

_customer_login_rate_limit = rate_limit("support:login", limit=10, window_seconds=300)
_customer_register_rate_limit = rate_limit("support:register", limit=5, window_seconds=3600)
_customer_write_rate_limit = rate_limit("support:write", limit=60, window_seconds=60)


def _not_found() -> AppError:
    return AppError(
        code="CONVERSATION_NOT_FOUND",
        message="Ticket not found.",
        status_code=404,
    )


async def _active_org(db: AsyncSession, org_slug: str):
    organization = await OrganizationRepository(db).get_by_slug(org_slug)
    if organization is None or organization.status != "active":
        raise AppError(
            code="ORGANIZATION_NOT_FOUND",
            message="This support portal is not available.",
            status_code=404,
        )
    return organization


async def _run_agent_reply(
    *,
    service: ConversationService,
    conversation: Conversation,
    customer_message: Message,
    organization_id: UUID,
    db: AsyncSession,
    settings: Settings,
    llm_factory: LLMFactory,
) -> tuple[MessageOut, AgentTurnOut]:
    """Run one agent turn with tenant-scoped knowledge retrieval."""

    async def retrieve(query: str) -> list[dict]:
        knowledge = KnowledgeService(
            db,
            get_embedding_provider(settings),
            chunk_size=settings.chunk_size_chars,
            chunk_overlap=settings.chunk_overlap_chars,
        )
        return await knowledge.search(
            organization_id=organization_id,
            query=query,
            top_k=settings.rag_top_k,
            candidate_k=settings.rag_candidate_k,
            min_score=settings.rag_min_score,
        )

    agent = AgentTurnService(
        llm_factory(),
        llm_model=settings.llm_default_model,
        system_prompt=None,
        retriever=retrieve,
    )
    return await service.run_agent_turn(
        conversation=conversation,
        customer_message=customer_message,
        agent=agent,
    )


@router.get("", response_model=SupportOrgOut)
async def get_support_org(
    org_slug: str = Path(...),
    db: AsyncSession = Depends(get_db_session),
) -> SupportOrgOut:
    """Public organization identity for the portal header and login page."""
    organization = await _active_org(db, org_slug)
    return SupportOrgOut(name=organization.name, slug=organization.slug)


@router.post(
    "/auth/register",
    response_model=CustomerAuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_customer_register_rate_limit)],
)
async def register_customer(
    body: CustomerRegisterRequest,
    request: Request,
    org_slug: str = Path(...),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> CustomerAuthResponse:
    """Create a consumer account inside this organization's support portal."""
    organization = await _active_org(db, org_slug)
    result = await CustomerAuthService(db, settings).register(
        organization=organization,
        email=str(body.email),
        password=body.password,
        name=body.name,
        ip_address=request.client.host if request.client else None,
    )
    return CustomerAuthResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        customer=CustomerOut.model_validate(result.customer),
    )


@router.post(
    "/auth/login",
    response_model=CustomerAuthResponse,
    dependencies=[Depends(_customer_login_rate_limit)],
)
async def login_customer(
    body: CustomerLoginRequest,
    org_slug: str = Path(...),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> CustomerAuthResponse:
    """Authenticate a consumer account for this support portal."""
    organization = await _active_org(db, org_slug)
    result = await CustomerAuthService(db, settings).login(
        organization=organization,
        email=str(body.email),
        password=body.password,
    )
    return CustomerAuthResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        customer=CustomerOut.model_validate(result.customer),
    )


@router.get("/auth/me", response_model=CustomerMeOut)
async def get_customer_me(
    ctx: CustomerContext = Depends(get_customer_context),
) -> CustomerMeOut:
    """Return the signed-in customer and their portal organization."""
    return CustomerMeOut(
        id=ctx.customer.id,
        organization_id=ctx.organization.id,
        email=ctx.customer.email or "",
        name=ctx.customer.name,
        organization_slug=ctx.organization.slug,
    )


@router.get("/conversations", response_model=PortalConversationListOut)
async def list_tickets(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationListOut:
    """List the signed-in customer's tickets."""
    return await ConversationService(db).list_conversations(
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/conversations",
    response_model=PortalConversationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_customer_write_rate_limit)],
)
async def create_ticket(
    body: StartConversationRequest,
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    llm_factory: LLMFactory = Depends(get_llm_factory),
) -> PortalConversationOut:
    """Open a new support ticket and answer its opening message."""
    service = ConversationService(db)
    ticket = await service.create_conversation(
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
        subject=body.subject,
        initial_message=body.initial_message,
    )
    # Commit the ticket and opening message before the LLM call so a provider
    # failure never loses the customer's text.
    await db.commit()

    if not (body.initial_message and body.initial_message.strip()):
        return ticket

    conversation = await service.get_conversation(
        conversation_id=UUID(ticket.id),
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    messages = await service.list_message_models(
        conversation_id=UUID(ticket.id),
        organization_id=ctx.organization.id,
    )
    opening_message = next((m for m in reversed(messages) if m.sender_type == "customer"), None)
    if conversation is None or opening_message is None:
        return ticket

    try:
        await _run_agent_reply(
            service=service,
            conversation=conversation,
            customer_message=opening_message,
            organization_id=ctx.organization.id,
            db=db,
            settings=settings,
            llm_factory=llm_factory,
        )
        await db.commit()
    except (RuntimeError, ValueError) as exc:
        # The ticket is already saved, so keep it usable and let the customer
        # retry rather than failing ticket creation.
        await db.rollback()
        logger.warning("Agent turn failed for new ticket %s: %s", ticket.id, exc)
        return ticket

    detail = await service.get_conversation_detail(
        conversation_id=UUID(ticket.id),
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    return detail.conversation if detail is not None else ticket


@router.get("/conversations/{conv_id}", response_model=PortalConversationDetailEnvelope)
async def get_ticket(
    conv_id: UUID,
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationDetailEnvelope:
    """Return one ticket with its full message history."""
    detail = await ConversationService(db).get_conversation_detail(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    if detail is None:
        raise _not_found()
    return detail


@router.post(
    "/conversations/{conv_id}/messages",
    response_model=ConversationTurnOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_customer_write_rate_limit)],
)
async def send_customer_message(
    conv_id: UUID,
    body: MessageIn,
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
    llm_factory: LLMFactory = Depends(get_llm_factory),
) -> ConversationTurnOut:
    """Persist a customer message and run the AI agent unless a human owns it."""
    service = ConversationService(db)
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    if conversation is None:
        raise _not_found()
    if conversation.status == "closed":
        raise AppError(
            code="TICKET_CLOSED",
            message="This ticket is closed. Open a new ticket to continue.",
            status_code=409,
        )

    customer_message = await service.create_message(
        conversation_id=conversation.id,
        organization_id=conversation.organization_id,
        sender_type="customer",
        sender_id=ctx.customer.id,
        content=body.content,
    )
    # Commit before the LLM call so the customer's text survives provider errors.
    await db.commit()

    if conversation.status in _AI_PAUSED_STATUSES:
        return ConversationTurnOut(
            customer_message=service.message_to_out(customer_message),
            ai_message=None,
            agent_run=None,
            ai_paused=True,
        )

    if conversation.status == "resolved":
        conversation.status = "open"
        await db.flush()

    try:
        ai_message, agent_run = await _run_agent_reply(
            service=service,
            conversation=conversation,
            customer_message=customer_message,
            organization_id=ctx.organization.id,
            db=db,
            settings=settings,
            llm_factory=llm_factory,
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
        ai_paused=False,
    )


@router.post("/conversations/{conv_id}/escalate", response_model=EscalateResponse)
async def escalate_ticket(
    conv_id: UUID,
    body: PortalEscalateRequest,
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> EscalateResponse:
    """Hand the ticket to a human support agent."""
    service = ConversationService(db)
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    if conversation is None:
        raise _not_found()
    if conversation.status == "escalated":
        raise AppError(
            code="ALREADY_ESCALATED",
            message="A human agent is already handling this ticket.",
            status_code=409,
        )
    escalation = await service.escalate_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
        request=body,
    )
    await db.commit()
    return escalation


@router.post(
    "/conversations/{conv_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_ticket_feedback(
    conv_id: UUID,
    body: FeedbackOut,
    ctx: CustomerContext = Depends(get_customer_context),
    db: AsyncSession = Depends(get_db_session),
) -> FeedbackResponse:
    """Submit post-resolution feedback for a ticket."""
    service = ConversationService(db)
    conversation = await service.get_conversation(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
    )
    if conversation is None:
        raise _not_found()
    feedback = await service.submit_feedback(
        conversation_id=conv_id,
        organization_id=ctx.organization.id,
        customer_id=ctx.customer.id,
        rating=body.rating,
        resolved_issue=body.resolved_issue,
        comment=body.comment,
    )
    await db.commit()
    return feedback
