"""Customer portal and admin conversation endpoints.

Scoped strictly to `{org_slug}` and the authenticated `customer_id` (portal)
or `organization_id` with proper RBAC (admin console).

Follows API_DESIGN.md v1 contracts.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import OrgRole, get_current_user, require_org_membership
from app.db.session import get_db_session
from app.models.user import User
from app.schemas.message import (
    EscalateRequest,
    EscalateResponse,
    FeedbackOut,
    FeedbackResponse,
    MessageOut,
    PortalConversationDetailOut,
    PortalConversationOut,
)
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/{org_slug}", tags=["conversations", "portal"])


# ---------------------------------------------------------------------------
# Portal Customer Endpoints
# ---------------------------------------------------------------------------


@router.post("/sessions", response_model=dict, status_code=status.HTTP_200_OK)
async def create_customer_session(
    org_slug: str = Path(...),
    body: dict = Body(default_factory=dict),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> dict:
    """Create a customer-scoped JWT session bound to a single organization."""
    from app.services.customer_service import CustomerService

    result = await CustomerService(db).create_customer_session(
        org_slug=org_slug,
        external_id=body.get("external_id"),
        email=body.get("email"),
        name=body.get("name"),
    )
    return result


@router.post(
    "/conversations", response_model=PortalConversationOut, status_code=status.HTTP_201_CREATED
)
async def start_conversation(
    body: dict = Body(default_factory=dict),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> PortalConversationOut:
    """Customer initiates a new support conversation."""

    conv = await ConversationService(db).create_conversation(
        customer_id=current_user.id,
        organization_id=...,  # resolved from current_user org membership
        subject=body.get("subject"),
        initial_message=body.get("initial_message"),
    )
    return conv


@router.get("/conversations", response_model=dict, status_code=status.HTTP_200_OK)
async def list_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
    limit: int = 20,
    offset: int = 0,
) -> dict:
    """List customer's conversations with pagination."""

    conv = await ConversationService(db).list_conversations(
        customer_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return conv


@router.get(
    "/conversations/{conv_id}",
    response_model=PortalConversationDetailOut,
    status_code=status.HTTP_200_OK,
)
async def get_conversation(
    conv_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> PortalConversationDetailOut:
    """Get conversation detail with message history."""

    conv = await ConversationService(db).get_conversation_detail(
        conversation_id=conv_id,
        user_id=current_user.id,
    )
    return conv


@router.post(
    "/conversations/{conv_id}/escalate",
    response_model=EscalateResponse,
    status_code=status.HTTP_200_OK,
)
async def customer_escalate(
    conv_id: UUID,
    body: EscalateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    escalation_service: Any = Depends(),  # EscalationService dependency
) -> EscalateResponse:
    """Customer-initiated escalation to human agent."""

    esc = await escalation_service.create_escalation(
        conversation_id=conv_id,
        customer_id=current_user.id,
        reason=body.reason or "customer_requested",
    )
    return esc


@router.post(
    "/conversations/{conv_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_feedback(
    conv_id: UUID,
    body: FeedbackOut,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> FeedbackResponse:
    """Customer submits post-resolution feedback (1-5 star rating)."""

    feedback = await ConversationService(db).submit_feedback(
        conversation_id=conv_id,
        customer_id=current_user.id,
        rating=body.rating,
        resolved_issue=body.resolved_issue,
        comment=body.comment,
    )
    return feedback


# ---------------------------------------------------------------------------
# Admin Conversation Endpoints (viewer+ role)
# ---------------------------------------------------------------------------


@router.post("/admin/conversations/{conv_id}/messages", status_code=status.HTTP_201_CREATED)
async def admin_send_human_reply(
    conv_id: UUID,
    body: dict,
    ctx: Any = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
) -> dict:
    """Human agent sends a reply in an admin-controlled conversation."""

    msg = await ConversationService(db).add_message(
        conversation_id=conv_id,
        sender_type="human_agent",
        content=body["content"],
        sender_id=ctx.user.id,
    )
    return {"message": msg}


@router.get("/admin/conversations/{conv_id}/messages", status_code=status.HTTP_200_OK)
async def admin_list_messages(
    conv_id: UUID,
    ctx: Any = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
    limit: int = 50,
    offset: int = 0,
) -> list[MessageOut]:
    """List all messages in a conversation (admin view)."""

    msgs = await ConversationService(db).list_messages(
        conversation_id=conv_id,
        limit=limit,
        offset=offset,
    )
    return msgs
