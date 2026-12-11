"""Analytics service for aggregating support metrics and audit logs.

Provides queries for admin dashboards, KPI charts, and audit log viewing.
All queries enforce organization-level data isolation.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Integer, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import AgentRun
from app.models.approval_request import ApprovalRequest
from app.models.audit_log import AuditLog
from app.models.conversation import Conversation, ConversationFeedback
from app.models.escalation import Escalation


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
        escalation_rate, avg_agent_latency_ms, avg_csat_rating, pending_approvals
        """
        # Set default date range (last 30 days if not specified)
        if not from_date:
            from_date = datetime.now(UTC)  # simplified
        if not to_date:
            to_date = datetime.now(UTC)  # simplified

        # Total conversations
        total_conv_result = await self.db.execute(
            select(func.count())
            .select_from(Conversation)
            .where(Conversation.organization_id == org_id)
        )
        total_conversations = total_conv_result.scalar() or 0

        # AI resolved count (conversations that ended in 'completed' status)
        ai_resolved_result = await self.db.execute(
            select(func.count())
            .select_from(Conversation)
            .where(
                Conversation.organization_id == org_id,
                Conversation.status == "completed",
            )
        )
        ai_resolved_count = ai_resolved_result.scalar() or 0

        # Resolution rate
        ai_resolution_rate = (
            round((ai_resolved_count / total_conversations * 100), 2)
            if total_conversations > 0
            else 0.0
        )

        # Escalation count
        escalation_result = await self.db.execute(
            select(func.count()).select_from(Escalation).where(Escalation.organization_id == org_id)
        )
        escalation_count = escalation_result.scalar() or 0

        # Escalation rate
        escalation_rate = (
            round((escalation_count / total_conversations * 100), 2)
            if total_conversations > 0
            else 0.0
        )

        # Average agent latency (from agent_runs that completed with latency_ms)
        avg_latency_result = await self.db.execute(
            select(func.avg(AgentRun.latency_ms))
            .select_from(AgentRun)
            .where(
                AgentRun.organization_id == org_id,
                AgentRun.latency_ms.isnot(None),
                AgentRun.status == "completed",
            )
        )
        avg_agent_latency = round(float(avg_latency_result.scalar() or 0), 2)

        # Average CSAT rating (from conversation_feedback)
        avg_csat_result = await self.db.execute(
            select(func.avg(ConversationFeedback.rating))
            .select_from(ConversationFeedback)
            .where(ConversationFeedback.organization_id == org_id)
        )
        avg_csat_rating = round(float(avg_csat_result.scalar() or 0), 2)

        # Pending approvals count
        pending_approvals_result = await self.db.execute(
            select(func.count())
            .select_from(ApprovalRequest)
            .where(
                ApprovalRequest.organization_id == org_id,
                ApprovalRequest.status == "pending",
            )
        )
        pending_approvals = pending_approvals_result.scalar() or 0

        return {
            "total_conversations": total_conversations,
            "ai_resolved_count": ai_resolved_count,
            "ai_resolution_rate": ai_resolution_rate,
            "escalation_count": escalation_count,
            "escalation_rate": escalation_rate,
            "avg_agent_latency_ms": avg_agent_latency,
            "avg_csat_rating": avg_csat_rating,
            "pending_approvals": pending_approvals,
        }

    async def get_analytics_agent_performance(
        self,
        org_id: UUID,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> dict:
        """Get agent performance metrics."""
        # Runs by status
        runs_by_status_result = await self.db.execute(
            select(AgentRun.status, func.count(AgentRun.id).label("total"))
            .select_from(AgentRun)
            .where(AgentRun.organization_id == org_id)
            .group_by(AgentRun.status)
        )
        runs_by_status = {row.status: row.total for row in runs_by_status_result.all()}

        # Top intents
        top_ints_result = await self.db.execute(
            select(AgentRun.intent, func.count(AgentRun.id).label("total"))
            .select_from(AgentRun)
            .where(
                AgentRun.organization_id == org_id,
                AgentRun.intent.isnot(None),
            )
            .group_by(AgentRun.intent)
            .order_by(func.count(AgentRun.id).desc())
            .limit(10)
        )
        top_intents = [{"intent": row.intent, "count": row.total} for row in top_ints_result.all()]

        # Average confidence
        avg_conf_result = await self.db.execute(
            select(func.avg(AgentRun.confidence_score))
            .select_from(AgentRun)
            .where(AgentRun.organization_id == org_id)
        )
        avg_confidence = round(float(avg_conf_result.scalar() or 0), 2)

        # Tool success rate is unavailable until tool_executions is modelled.
        tool_success_rate = 0.0

        # Daily volume
        daily_volume_result = await self.db.execute(
            select(
                func.extract("day", AgentRun.started_at).cast(Integer).label("day"),
                func.count(AgentRun.id).label("total"),
            )
            .select_from(AgentRun)
            .where(AgentRun.organization_id == org_id)
            .group_by(func.extract("day", AgentRun.started_at))
            .order_by(func.extract("day", AgentRun.started_at))
            .limit(30)
        )
        daily_volume = [
            {"day": int(row.day), "count": row.total} for row in daily_volume_result.all()
        ]

        return {
            "runs_by_status": runs_by_status,
            "top_intents": top_intents,
            "avg_confidence": avg_confidence,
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
        query = select(AuditLog).where(AuditLog.organization_id == org_id)

        if action:
            query = query.where(AuditLog.action == action)
        if actor_type:
            query = query.where(AuditLog.actor_type == actor_type)

        # Count total
        count_query = (
            select(func.count()).select_from(AuditLog).where(AuditLog.organization_id == org_id)
        )
        if action:
            count_query = count_query.where(AuditLog.action == action)
        if actor_type:
            count_query = count_query.where(AuditLog.actor_type == actor_type)
        total = (await self.db.execute(count_query)).scalar() or 0

        # Apply ordering and pagination
        query = query.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
        result = await self.db.execute(query)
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
            "total": total,
            "limit": limit,
            "offset": offset,
        }
