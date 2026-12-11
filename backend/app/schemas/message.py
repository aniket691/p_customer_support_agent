"""Message schemas for the AegisSupport API.

Follows API_DESIGN.md contracts and Pydantic v2 patterns.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MessageIn(BaseModel):
    """Input schema for sending a customer message.

    Used by `POST /portal/{org_slug}/conversations/{conv_id}/messages`.
    """

    content: str = Field(..., min_length=1, max_length=5000, description="Customer message content")

    @field_validator("content")
    @classmethod
    def strip_content(cls, v: str) -> str:
        return v.strip()


class StartConversationRequest(BaseModel):
    """Input schema for opening a portal conversation."""

    subject: str | None = Field(default=None, max_length=255)
    initial_message: str | None = Field(default=None, max_length=5000)

    @field_validator("initial_message")
    @classmethod
    def strip_initial_message(cls, v: str | None) -> str | None:
        return v.strip() if isinstance(v, str) and v.strip() else None


class MessageOut(BaseModel):
    """Output schema for a message in a conversation."""

    id: str = Field(..., description="Message UUID")
    conversation_id: str = Field(..., description="Conversation UUID")
    sender_type: str = Field(..., description="customer | ai | human_agent | system")
    sender_id: str | None = Field(None, description="customer_id or user_id")
    content: str = Field(..., description="Message text content")
    content_type: str = Field("text", description="text | markdown | tool_event | approval_request")
    citations: list[dict] | None = Field(None, description="Knowledge base citations")
    metadata: dict | None = Field(default_factory=dict, description="Additional metadata")
    created_at: str = Field(..., description="ISO-8601 timestamp")


class FeedbackOut(BaseModel):
    """Input schema for submitting conversation feedback."""

    rating: int = Field(..., ge=1, le=5, description="1-5 star rating")
    resolved_issue: bool = Field(..., description="Whether the issue was resolved")
    comment: str | None = Field(None, max_length=1000, description="Optional written comment")


class ToolOut(BaseModel):
    """Output schema for a tool registry entry.

    Encrypted credentials are never serialized; `has_auth_config` only signals
    that outbound auth headers are configured.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    description: str
    tool_type: str
    endpoint_url: str | None = None
    http_method: str | None = None
    input_schema: dict
    output_schema: str | None = None
    required_permission: str
    risk_level: str
    requires_approval: bool
    timeout_ms: int
    is_enabled: bool
    has_auth_config: bool = False
    created_at: datetime
    updated_at: datetime


class ToolCreate(BaseModel):
    """Input schema for creating a tool."""

    name: str = Field(..., min_length=1, max_length=100)
    slug: str = Field(..., min_length=1, max_length=80, pattern=r"^[a-z0-9_]+$")
    description: str = Field(..., min_length=1)
    tool_type: str = Field(..., pattern=r"^(webhook|http_api|builtin)$")
    endpoint_url: str | None = Field(None, max_length=500)
    http_method: str | None = Field(None, pattern=r"^(GET|POST|PUT|PATCH|DELETE)$")
    input_schema: dict = Field(..., description="JSON Schema for argument validation")
    output_schema: str | None = Field(None, max_length=500, description="Expected response schema")
    auth_config: dict[str, Any] | None = Field(
        default=None,
        description="Outbound auth headers, encrypted at rest and never returned",
    )
    required_permission: str = Field(default="tools:execute", max_length=80)
    risk_level: str = Field(default="low", pattern=r"^(low|medium|high)$")
    requires_approval: bool = Field(default=False)
    timeout_ms: int = Field(default=5000, ge=500, le=30000)


class ToolUpdate(BaseModel):
    """Input schema for updating a tool (partial update)."""

    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, min_length=1)
    endpoint_url: str | None = Field(None, max_length=500)
    http_method: str | None = Field(None, pattern=r"^(GET|POST|PUT|PATCH|DELETE)$")
    input_schema: dict | None = Field(None, description="JSON Schema for argument validation")
    output_schema: str | None = Field(None, max_length=500, description="Expected response schema")
    auth_config: dict[str, Any] | None = Field(
        default=None,
        description="Replacement outbound auth headers; omit to keep existing",
    )
    required_permission: str | None = Field(None, max_length=80)
    risk_level: str | None = Field(None, pattern=r"^(low|medium|high)$")
    requires_approval: bool | None = Field(None)
    timeout_ms: int | None = Field(None, ge=500, le=30000)
    is_enabled: bool | None = Field(None)


class ToolTestInput(BaseModel):
    """Input schema for testing a tool."""

    input_payload: dict = Field(..., description="Tool input arguments conforming to input_schema")
    conversation_id: UUID | None = Field(
        default=None,
        description="Optional conversation context used to route an approval request",
    )


class ToolTestOutput(BaseModel):
    """Output schema for testing a tool."""

    success: bool
    status: str
    output_payload: dict[str, Any] | str | None = None
    duration_ms: int
    error: str | None = None
    requires_approval: bool
    approval_id: str | None = None


class ApprovalCreate(BaseModel):
    """Input schema for creating an approval request."""

    approval_id: str
    tool_slug: str
    input_payload: dict
    risk_level: str
    required_permission: str


class ApprovalApprove(BaseModel):
    """Input schema for approving an approval request."""

    note: str | None = Field(None, max_length=500)


class ApprovalReject(BaseModel):
    """Input schema for rejecting an approval request."""

    note: str = Field(..., max_length=500)


class EscalateRequest(BaseModel):
    """Input schema for escalation requests."""

    conversation_id: UUID
    reason: str | None = Field(None, description="Reason for escalation")
    reason_detail: str | None = Field(None, max_length=500)


class AssignEscalationRequest(BaseModel):
    """Input schema for assigning an escalation to a support user."""

    assigned_to: UUID


class ResolveEscalationRequest(BaseModel):
    """Input schema for resolving an escalation."""

    resolution_notes: str | None = Field(default=None, max_length=2000)


class EscalateResponse(BaseModel):
    """Response schema for escalation creation."""

    id: str
    conversation_id: str
    reason: str
    reason_detail: str
    status: str
    created_at: str
    assigned_to: str | None = None


class EscalationOut(BaseModel):
    """Output schema for an escalation record."""

    id: str
    conversation_id: str
    reason: str
    reason_detail: str
    status: str
    created_at: str
    assigned_to: str | None = None


class ApprovalRequestOut(BaseModel):
    """Output schema for an approval request."""

    approval_id: str
    status: str
    tool_slug: str
    risk_level: str
    payload_preview: dict
    created_at: str
    reviewed_by: str | None = None
    review_note: str | None = None
    reviewed_at: str | None = None


class FeedbackResponse(BaseModel):
    """Response schema for feedback submission."""

    id: str
    conversation_id: str
    rating: int
    resolved_issue: bool
    comment: str | None
    created_at: str


class PortalConversationOut(BaseModel):
    """Summary output for a conversation in the portal list."""

    id: str
    organization_id: str
    customer_id: str
    ticket_ref: str
    subject: str | None
    channel: str
    status: str  # open, ai_handling, waiting_approval, escalated, resolved, closed
    priority: str  # low, normal, high, urgent
    last_message_at: str | None
    created_at: str


class PortalConversationDetailOut(PortalConversationOut):
    """Detailed conversation output with full message history."""

    messages: list[MessageOut]
    agent_run: dict | None = None


class PortalConversationListOut(BaseModel):
    """Paginated list of a customer's conversations."""

    items: list[PortalConversationOut]
    total: int
    limit: int
    offset: int


class PortalConversationDetailEnvelope(BaseModel):
    """Conversation summary plus its full message history."""

    conversation: PortalConversationOut
    messages: list[MessageOut]


class AgentTurnOut(BaseModel):
    """Summary of one agent turn, returned with the AI reply."""

    status: str
    conversation_status: str
    intent: str | None = None
    goal: str | None = None
    plan: list[str] = Field(default_factory=list)
    verification: dict = Field(default_factory=dict)
    confidence: float = 0.0
    latency_ms: int = 0
    resolved: bool = False
    trace: list[str] = Field(default_factory=list)
    citations: list[dict] = Field(default_factory=list)


class ConversationTurnOut(BaseModel):
    """Result of posting a customer message and running the agent."""

    customer_message: MessageOut
    ai_message: MessageOut | None = None
    agent_run: AgentTurnOut | None = None
    ai_paused: bool = False


class PortalEscalateRequest(BaseModel):
    """Customer-initiated escalation payload."""

    reason: str | None = Field(default=None, max_length=40)
    reason_detail: str | None = Field(default=None, max_length=500)


class AdminConversationOut(PortalConversationOut):
    """Admin view of a conversation, including the customer identity."""

    customer_name: str | None = None
    customer_email: str | None = None
    assigned_user_id: str | None = None
    last_message_preview: str | None = None


class AdminConversationListOut(BaseModel):
    """Paginated inbox view across every customer in an organization."""

    items: list[AdminConversationOut]
    total: int
    limit: int
    offset: int


class AdminConversationDetailEnvelope(BaseModel):
    """Admin conversation summary plus full message history."""

    conversation: AdminConversationOut
    messages: list[MessageOut]


class ConversationUpdate(BaseModel):
    """Staff-side ticket updates: status, priority, and assignment."""

    status: (
        Literal["open", "ai_handling", "waiting_approval", "escalated", "resolved", "closed"] | None
    ) = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assigned_user_id: UUID | None = None


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: str
    db: str = "up"
    redis: str = "up"
