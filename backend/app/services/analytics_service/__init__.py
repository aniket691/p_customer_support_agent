"""Analytics service for aggregating support metrics and audit logs.

Provides queries for admin dashboards, KPI charts, and audit log viewing.
Every query enforces organization-level isolation and honors the requested
date window; an omitted window defaults to the last 30 days.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import AgentRun
from app.models.approval_request import ApprovalRequest
from app.models.audit_log import AuditLog
from app.models.conversation import Conversation, ConversationFeedback
from app.models.escalation import Escalation
from app.models.tool_execution import ToolExecution, ToolExecutionStatus

_DEFAULT_WINDOW_DAYS = 30
_MAX_VOLUME_DAYS = 31


def _as_utc(value: datetime) -> datetime:
    """Treat naive timestamps as UTC so comparisons never mix offsets."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _resolve_range(
    from_date: datetime | None,
    to_date: datetime | None,
) -> tuple[datetime, datetime]:
    """Resolve an optional window into a concrete inclusive UTC range."""
    end = _as_utc(to_date) if to_date else datetime.now(UTC)
    start = _as_utc(from_date) if from_date else end - timedelta(days=_DEFAULT_WINDOW_DAYS)
    # A backwards window is kept as-is so it matches nothing instead of
    # silently widening into data the caller did not ask for.
    return start, end


class AnalyticsService:
    """Service layer for analytics and metric aggregation."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_analytics_overview(
        self,
        org_id: UUID,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> dict:
        """Get overall analytics overview for an organization.

        Returns KPIs: total_conversations, ai_resolved_count, ai_resolution_rate,
        escalation_count, escalation_rate, avg_agent_latency_ms,
        avg_csat_rating, pending_approvals.
        """
        start, end = _resolve_range(from_date, to_date)

        total_conversations = await self._count(
            Conversation,
            Conversation.organization_id == org_id,
            Conversation.created_at.between(start, end),
        )

        # A ticket is AI-resolved only when the workflow marked it `resolved`.
        ai_resolved_count = await self._count(
            Conversation,
            Conversation.organization_id == org_id,
            Conversation.status == "resolved",
            Conversation.created_at.between(start, end),
        )

        escalation_count = await self._count(
            Escalation,
            Escalation.organization_id == org_id,
            Escalation.created_at.between(start, end),
        )

        avg_latency = await self.db.scalar(
            select(func.avg(AgentRun.latency_ms)).where(
                AgentRun.organization_id == org_id,
                AgentRun.latency_ms.isnot(None),
                AgentRun.started_at.between(start, end),
            )
        )

        avg_csat = await self.db.scalar(
            select(func.avg(ConversationFeedback.rating)).where(
                ConversationFeedback.organization_id == org_id,
                ConversationFeedback.created_at.between(start, end),
            )
        )

        pending_approvals = await self._count(
            ApprovalRequest,
            ApprovalRequest.organization_id == org_id,
            ApprovalRequest.status == "pending",
        )

        return {
            "total_conversations": int(total_conversations),
            "ai_resolved_count": int(ai_resolved_count),
            "ai_resolution_rate": _percentage(ai_resolved_count, total_conversations),
            "escalation_count": int(escalation_count),
            "escalation_rate": _percentage(escalation_count, total_conversations),
            "avg_agent_latency_ms": round(float(avg_latency or 0.0), 2),
            "avg_csat_rating": round(float(avg_csat or 0.0), 2),
            "pending_approvals": int(pending_approvals),
        }

    async def get_analytics_agent_performance(
        self,
        org_id: UUID,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> dict:
        """Get agent performance metrics for a date window."""
        start, end = _resolve_range(from_date, to_date)

        status_rows = await self.db.execute(
            select(AgentRun.status, func.count(AgentRun.id))
            .where(
                AgentRun.organization_id == org_id,
                AgentRun.started_at.between(start, end),
            )
            .group_by(AgentRun.status)
        )
        runs_by_status = {row[0]: int(row[1]) for row in status_rows.all()}

        intent_rows = await self.db.execute(
            select(AgentRun.intent, func.count(AgentRun.id))
            .where(
                AgentRun.organization_id == org_id,
                AgentRun.intent.isnot(None),
                AgentRun.started_at.between(start, end),
            )
            .group_by(AgentRun.intent)
            .order_by(func.count(AgentRun.id).desc())
            .limit(10)
        )
        top_intents = [{"intent": row[0], "count": int(row[1])} for row in intent_rows.all()]

        avg_confidence = await self.db.scalar(
            select(func.avg(AgentRun.confidence_score)).where(
                AgentRun.organization_id == org_id,
                AgentRun.started_at.between(start, end),
            )
        )

        tool_success_rate = await self._tool_success_rate(org_id, start, end)
        daily_volume = await self._daily_volume(org_id, start, end)

        return {
            "runs_by_status": runs_by_status,
            "top_intents": top_intents,
            "avg_confidence": round(float(avg_confidence or 0.0), 2),
            "tool_success_rate": tool_success_rate,
            "daily_volume": daily_volume,
        }

    async def get_audit_logs(
        self,
        org_id: UUID,
        action: str | None = None,
        actor_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict:
        """Get audit logs for an organization with filtering and pagination."""
        filters = [AuditLog.organization_id == org_id]
        if action:
            filters.append(AuditLog.action == action)
        if actor_type:
            filters.append(AuditLog.actor_type == actor_type)

        total = await self._count(AuditLog, *filters)

        result = await self.db.execute(
            select(AuditLog)
            .where(*filters)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        logs = result.scalars().all()

        return {
            "items": [
                {
                    "id": str(log.id),
                    "actor_type": log.actor_type,
                    "actor_id": str(log.actor_id) if log.actor_id else None,
                    "action": log.action,
                    "resource_type": log.resource_type,
                    "resource_id": str(log.resource_id) if log.resource_id else None,
                    "details": log.details,
                    "ip_address": str(log.ip_address) if log.ip_address else None,
                    "created_at": log.created_at.isoformat()
                    if hasattr(log.created_at, "isoformat")
                    else str(log.created_at),
                }
                for log in logs
            ],
            "total": int(total),
            "limit": limit,
            "offset": offset,
        }

    async def _count(self, model, *filters) -> int:
        """Count rows of ``model`` matching every filter."""
        return int(
            await self.db.scalar(select(func.count()).select_from(model).where(*filters)) or 0
        )

    async def _tool_success_rate(
        self,
        org_id: UUID,
        start: datetime,
        end: datetime,
    ) -> float:
        """Percentage of finished tool executions that succeeded."""
        result = await self.db.execute(
            select(ToolExecution.status, func.count(ToolExecution.id))
            .where(
                ToolExecution.organization_id == org_id,
                ToolExecution.created_at.between(start, end),
                ToolExecution.status.in_(
                    [
                        ToolExecutionStatus.SUCCEEDED.value,
                        ToolExecutionStatus.FAILED.value,
                    ]
                ),
            )
            .group_by(ToolExecution.status)
        )
        counts = {row[0]: int(row[1]) for row in result.all()}
        succeeded = counts.get(ToolExecutionStatus.SUCCEEDED.value, 0)
        failed = counts.get(ToolExecutionStatus.FAILED.value, 0)
        return _percentage(succeeded, succeeded + failed)

    async def _daily_volume(
        self,
        org_id: UUID,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, object]]:
        """Return a zero-filled per-day agent-run series for the window."""
        result = await self.db.execute(
            select(
                func.date(AgentRun.started_at).label("day"),
                func.count(AgentRun.id),
            )
            .where(
                AgentRun.organization_id == org_id,
                AgentRun.started_at.between(start, end),
            )
            .group_by(func.date(AgentRun.started_at))
        )
        counts = {str(row[0])[:10]: int(row[1]) for row in result.all()}

        first_day = start.astimezone(UTC).date()
        last_day = end.astimezone(UTC).date()
        if last_day < first_day:
            last_day = first_day
        if (last_day - first_day).days + 1 > _MAX_VOLUME_DAYS:
            first_day = last_day - timedelta(days=_MAX_VOLUME_DAYS - 1)

        return [
            {"date": day.isoformat(), "count": counts.get(day.isoformat(), 0)}
            for day in _date_range(first_day, last_day)
        ]


def _percentage(numerator: int, denominator: int) -> float:
    """Return ``numerator / denominator`` as a rounded percentage."""
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator * 100, 2)


def _date_range(first: date, last: date):
    """Yield every date from ``first`` through ``last`` inclusive."""
    current = first
    while current <= last:
        yield current
        current += timedelta(days=1)
