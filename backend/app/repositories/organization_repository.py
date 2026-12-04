from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization, OrgMembership, OrgRole


class OrganizationRepository:
    """Tenant-scoped data access for organizations and memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def slug_exists(self, slug: str) -> bool:
        stmt = select(Organization.id).where(Organization.slug == slug).limit(1)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def get_by_id(self, organization_id: UUID) -> Organization | None:
        stmt = select(Organization).where(Organization.id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        stmt = select(Organization).where(Organization.slug == slug)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        name: str,
        slug: str,
        settings: dict[str, Any] | None = None,
    ) -> Organization:
        org = Organization(name=name.strip(), slug=slug, settings=settings or {})
        self.session.add(org)
        await self.session.flush()
        return org

    async def list_for_user(self, user_id: UUID) -> list[tuple[Organization, str]]:
        stmt = (
            select(Organization, OrgMembership.role)
            .join(OrgMembership, OrgMembership.organization_id == Organization.id)
            .where(OrgMembership.user_id == user_id)
            .order_by(Organization.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]

    async def get_membership(self, *, organization_id: UUID, user_id: UUID) -> OrgMembership | None:
        stmt = (
            select(OrgMembership)
            .where(
                OrgMembership.organization_id == organization_id,
                OrgMembership.user_id == user_id,
            )
            .options(selectinload(OrgMembership.organization), selectinload(OrgMembership.user))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_membership_by_id(
        self, *, organization_id: UUID, member_id: UUID
    ) -> OrgMembership | None:
        stmt = (
            select(OrgMembership)
            .where(
                OrgMembership.organization_id == organization_id,
                OrgMembership.id == member_id,
            )
            .options(selectinload(OrgMembership.user))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_members(self, *, organization_id: UUID) -> list[OrgMembership]:
        stmt = (
            select(OrgMembership)
            .where(OrgMembership.organization_id == organization_id)
            .options(selectinload(OrgMembership.user))
            .order_by(OrgMembership.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_owners(self, *, organization_id: UUID) -> int:
        stmt = select(func.count(OrgMembership.id)).where(
            OrgMembership.organization_id == organization_id,
            OrgMembership.role == OrgRole.OWNER.value,
        )
        result = await self.session.execute(stmt)
        return int(result.scalar_one() or 0)

    async def add_membership(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        role: OrgRole,
        invited_by: UUID | None = None,
    ) -> OrgMembership:
        membership = OrgMembership(
            organization_id=organization_id,
            user_id=user_id,
            role=role.value,
            invited_by=invited_by,
        )
        self.session.add(membership)
        await self.session.flush()
        return membership

    async def delete_membership(self, membership: OrgMembership) -> None:
        await self.session.delete(membership)
        await self.session.flush()
