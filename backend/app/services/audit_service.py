from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import ActorType, AuditLog
from app.repositories.audit_repository import AuditRepository


class AuditService:
    """Records immutable, tenant-scoped security and domain audit events."""

    def __init__(self, db: AsyncSession) -> None:
        self.repo = AuditRepository(db)

    async def record(
        self,
        *,
        organization_id: UUID,
        actor_type: ActorType,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: UUID | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        return await self.repo.create(
            organization_id=organization_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details,
            ip_address=ip_address,
        )
