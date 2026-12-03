"""Tool model for the AegisSupport registry.

Registers external HTTP/webhook tools or built-in integrations with strict
JSON input/output schemas, encrypted credentials, timeout limits, risk levels,
and human approval gates.

ADR-004: Deterministic Backend Tool Gate — LLM tool-calling produces proposals
only; Python ToolPermissionService and ApprovalService enforce schemas, scopes,
SSRF rules, and human approval gates.
"""

from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


class Tool(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Tool registry entry for organization-specific business integrations.

    Each tool is owned by a single organization and has strict input/output
    JSON Schemas that the LangGraph planner must respect. Tools with
    `requires_approval == True` or `risk_level == 'high'` cannot execute
    autonomously — the backend forces ApprovalRequest creation and pauses
    LangGraph execution via interrupt().
    """

    __tablename__ = "tools"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(
        String(80), unique=True, index=True, nullable=False
    )  # Function identifier exposed to planner
    description: Mapped[str] = mapped_column(Text, nullable=False)
    tool_type: Mapped[str] = mapped_column(String(20), nullable=False)  # webhook, http_api, builtin
    endpoint_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )  # Validated HTTPS URL
    http_method: Mapped[str | None] = mapped_column(
        String(10), nullable=True
    )  # GET, POST, PUT, PATCH, DELETE
    input_schema: Mapped[dict] = mapped_column(
        JSONType,
        nullable=False,
    )  # JSON Schema for strict argument validation
    output_schema: Mapped[str | None] = mapped_column(
        String(500), nullable=True
    )  # Optional expected response schema
    required_permission: Mapped[str] = mapped_column(
        String(80),
        nullable=False,
        default="tools:execute",
    )  # Backend permission key
    risk_level: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="low",
    )  # low, medium, high
    requires_approval: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )  # Forces human approval before execution
    timeout_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5000,
    )  # Bounded 500..30000
    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )
