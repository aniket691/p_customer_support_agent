"""Admin analytics and audit log endpoints.

Scoped to `{org_id}` with proper RBAC:
- `viewer` can view analytics and audit logs
- `admin` and `owner` have full access
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.dependencies import OrgRole, require_org_membership
from app.db.session import get_db_session
from app.schemas.message import (
    HealthResponse,
    ReadinessResponse,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/{org_id}", tags=["admin", "analytics"])


# ---------------------------------------------------------------------------
# Analytics Endpoints
# ---------------------------------------------------------------------------


@router.get("/analytics/overview", response_model=dict, status_code=status.HTTP_200_OK)
async def analytics_overview(
    org_id: UUID = Path(...),
    from_date: str | None = None,
    to_date: str | None = None,
    ctx: Any = Depends(require_org_membership(OrgRole.viewer)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> dict:
    """Get analytics overview for an organization."""
    service = AnalyticsService(db)
    return await service.get_analytics_overview(
        org_id=org_id,
        from_date=from_date,
        to_date=to_date,
    )


@router.get("/analytics/agent-performance", response_model=dict, status_code=status.HTTP_200_OK)
async def analytics_agent_performance(
    org_id: UUID = Path(...),
    from_date: str | None = None,
    to_date: str | None = None,
    ctx: Any = Depends(require_org_membership(OrgRole.viewer)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> dict:
    """Get agent performance analytics."""
    service = AnalyticsService(db)
    return await service.get_analytics_agent_performance(
        org_id=org_id,
        from_date=from_date,
        to_date=to_date,
    )


# ---------------------------------------------------------------------------
# Audit Log Endpoints
# ---------------------------------------------------------------------------


@router.get("/audit-logs", response_model=dict, status_code=status.HTTP_200_OK)
async def audit_logs(
    org_id: UUID = Path(...),
    action: str | None = None,
    actor_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
    ctx: Any = Depends(require_org_membership(OrgRole.viewer)),
    db: AsyncSession = Depends(get_db_session),
    settings: Any = Depends(get_settings),
) -> dict:
    """Get audit logs for an organization."""
    service = AnalyticsService(db)
    return await service.get_audit_logs(
        org_id=org_id,
        action=action,
        actor_type=actor_type,
        limit=limit,
        offset=offset,
    )


# ---------------------------------------------------------------------------
# Health Check
# ---------------------------------------------------------------------------


@router.get("/health", response_model=HealthResponse, status_code=status.HTTP_200_OK)
async def admin_health() -> HealthResponse:
    """Admin health check."""
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=ReadinessResponse, status_code=status.HTTP_200_OK)
async def admin_health_ready() -> ReadinessResponse:
    """Admin readiness check."""
    return ReadinessResponse(
        status="ready",
        db="up",
        redis="up",
    )
