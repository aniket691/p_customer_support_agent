"""Admin analytics and audit log endpoints.

Scoped to ``{org_id}`` with organization RBAC: any member (viewer and above)
can read analytics and audit logs. Mutating admin operations live elsewhere.
Mount path: ``/organizations/{org_id}/analytics`` and ``/organizations/{org_id}/audit-logs``.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import OrgContext, OrgRole, require_org_membership
from app.db.session import get_db_session
from app.schemas.analytics import (
    AgentPerformanceOut,
    AnalyticsOverviewOut,
    AuditLogListOut,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/{org_id}", tags=["admin", "analytics"])


@router.get(
    "/analytics/overview",
    response_model=AnalyticsOverviewOut,
    status_code=status.HTTP_200_OK,
)
async def analytics_overview(
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> AnalyticsOverviewOut:
    """Get the KPI overview for an organization."""
    data = await AnalyticsService(db).get_analytics_overview(
        org_id=ctx.organization.id,
        from_date=from_date,
        to_date=to_date,
    )
    return AnalyticsOverviewOut.model_validate(data)


@router.get(
    "/analytics/agent-performance",
    response_model=AgentPerformanceOut,
    status_code=status.HTTP_200_OK,
)
async def analytics_agent_performance(
    from_date: datetime | None = None,
    to_date: datetime | None = None,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> AgentPerformanceOut:
    """Get agent run performance analytics."""
    data = await AnalyticsService(db).get_analytics_agent_performance(
        org_id=ctx.organization.id,
        from_date=from_date,
        to_date=to_date,
    )
    return AgentPerformanceOut.model_validate(data)


@router.get("/audit-logs", response_model=AuditLogListOut, status_code=status.HTTP_200_OK)
async def audit_logs(
    action: str | None = None,
    actor_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> AuditLogListOut:
    """List tenant-scoped audit log entries."""
    data = await AnalyticsService(db).get_audit_logs(
        org_id=ctx.organization.id,
        action=action,
        actor_type=actor_type,
        limit=limit,
        offset=offset,
    )
    return AuditLogListOut.model_validate(data)
