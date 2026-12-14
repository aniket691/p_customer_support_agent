"""Typed response schemas for the tenant analytics and audit endpoints.

The service layer returns plain dictionaries for easy aggregation, but the API
validates them against these models so the dashboard contract cannot drift
silently and the OpenAPI document describes the real shapes.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AnalyticsOverviewOut(BaseModel):
    """Organization KPI snapshot for a date window."""

    total_conversations: int = 0
    ai_resolved_count: int = 0
    ai_resolution_rate: float = 0.0
    escalation_count: int = 0
    escalation_rate: float = 0.0
    avg_agent_latency_ms: float = 0.0
    avg_csat_rating: float = 0.0
    pending_approvals: int = 0


class TopIntentOut(BaseModel):
    """One detected intent and how often it occurred."""

    intent: str
    count: int


class DailyVolumePoint(BaseModel):
    """Agent runs for one calendar day (UTC)."""

    date: str
    count: int


class AgentPerformanceOut(BaseModel):
    """Agent quality and throughput metrics for a date window."""

    runs_by_status: dict[str, int] = Field(default_factory=dict)
    top_intents: list[TopIntentOut] = Field(default_factory=list)
    avg_confidence: float = 0.0
    tool_success_rate: float = 0.0
    daily_volume: list[DailyVolumePoint] = Field(default_factory=list)


class AuditLogEntryOut(BaseModel):
    """One tenant-scoped audit log row."""

    id: str
    actor_type: str
    actor_id: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any] | None = None
    ip_address: str | None = None
    created_at: str


class AuditLogListOut(BaseModel):
    """Paginated audit log response."""

    items: list[AuditLogEntryOut] = Field(default_factory=list)
    total: int = 0
    limit: int
    offset: int
