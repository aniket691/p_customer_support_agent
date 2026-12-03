"""Agent configuration and run models for LangGraph orchestration."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class AgentConfig(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Organization-specific AI agent configuration.

    One active config per organization. Controls LLM model, temperature,
    enabled features (RAG, tools, auto-escalation), and confidence thresholds.
    """

    __tablename__ = "agent_configs"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    persona: Mapped[str] = mapped_column(
        String(255), nullable=False, default="Helpful, concise, accurate"
    )
    llm_provider: Mapped[str] = mapped_column(String(50), nullable=False, default="groq")
    llm_model: Mapped[str] = mapped_column(
        String(100), nullable=False, default="llama-3.3-70b-versatile"
    )
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.2)
    max_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=1024)
    confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    auto_escalate_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=0.40)
    enabled_features: Mapped[dict] = mapped_column(
        JSONType,
        nullable=False,
        default=lambda: {"rag": True, "tools": True, "auto_escalate": True},
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AgentRun(Base, UUIDPrimaryKeyMixin):
    """Persistent record of a LangGraph agent execution turn.

    Stores the full execution trace: intent, goal, plan, retrieved citations,
    tool proposals/executions, verification results, and final response.
    """

    __tablename__ = "agent_runs"

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    conversation_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    trigger_message_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    # "org:{org_id}:conv:{conv_id}"
    thread_id: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(25), nullable=False, default="running", index=True)
    intent: Mapped[str | None] = mapped_column(String(100), nullable=True)
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    verification_result: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_usage: Mapped[dict] = mapped_column(
        JSONType,
        nullable=False,
        default=lambda: {"prompt": 0, "completion": 0, "total": 0},
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
