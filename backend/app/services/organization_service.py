from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import OrgContext
from app.core.exceptions import AppError
from app.core.slugs import generate_unique_org_slug, slugify
from app.models.audit_log import ActorType
from app.models.organization import OrgMembership, OrgRole
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.organization import (
    MemberOut,
    OrganizationDetailOut,
    OrganizationDetailWithRoleOut,
    OrganizationUpdateRequest,
)
from app.services.audit_service import AuditService


def _to_member_out(membership: OrgMembership) -> MemberOut:
    return MemberOut(
        id=membership.id,
        user_id=membership.user_id,
        email=membership.user.email,
        full_name=membership.user.full_name,
        role=membership.role,
        created_at=membership.created_at,
    )


class OrganizationService:
    """Business logic for multi-tenant organizations, memberships, and RBAC."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.orgs = OrganizationRepository(db)
        self.users = UserRepository(db)
        self.audit = AuditService(db)

    async def create_organization(
        self,
        *,
        user_id: UUID,
        name: str,
        requested_slug: str | None = None,
        ip_address: str | None = None,
    ) -> OrganizationDetailWithRoleOut:
        if requested_slug is not None:
            normalized_slug = slugify(requested_slug)
            if await self.orgs.slug_exists(normalized_slug):
                raise AppError(
                    code="SLUG_ALREADY_TAKEN",
                    message="An organization with this slug already exists.",
                    status_code=409,
                )
            slug = normalized_slug
        else:
            slug = await generate_unique_org_slug(self.orgs, preferred=name)

        org = await self.orgs.create(name=name, slug=slug)
        await self.orgs.add_membership(
            organization_id=org.id,
            user_id=user_id,
            role=OrgRole.OWNER,
        )
        await self.audit.record(
            organization_id=org.id,
            actor_type=ActorType.USER,
            actor_id=user_id,
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            details={"name": org.name, "slug": org.slug},
            ip_address=ip_address,
        )
        await self.db.commit()

        return OrganizationDetailWithRoleOut(
            id=org.id,
            name=org.name,
            slug=org.slug,
            status=org.status,
            settings=org.settings,
            role=OrgRole.OWNER.value,
        )

    async def list_organizations(self, user_id: UUID) -> list[OrganizationDetailWithRoleOut]:
        rows = await self.orgs.list_for_user(user_id)
        return [
            OrganizationDetailWithRoleOut(
                id=org.id,
                name=org.name,
                slug=org.slug,
                status=org.status,
                settings=org.settings,
                role=role,
            )
            for org, role in rows
        ]

    async def get_organization(self, ctx: OrgContext) -> OrganizationDetailOut:
        return OrganizationDetailOut.model_validate(ctx.organization)

    async def update_organization(
        self,
        *,
        ctx: OrgContext,
        payload: OrganizationUpdateRequest,
        ip_address: str | None = None,
    ) -> OrganizationDetailOut:
        org = ctx.organization
        changes: dict[str, Any] = {}

        if payload.name is not None:
            org.name = payload.name.strip()
            changes["name"] = org.name
        if payload.status is not None:
            org.status = payload.status.value
            changes["status"] = org.status
        if payload.settings is not None:
            org.settings = {**org.settings, **payload.settings}
            changes["settings_keys"] = sorted(payload.settings.keys())

        if changes:
            await self.audit.record(
                organization_id=org.id,
                actor_type=ActorType.USER,
                actor_id=ctx.user.id,
                action="organization.updated",
                resource_type="organization",
                resource_id=org.id,
                details=changes,
                ip_address=ip_address,
            )
            await self.db.commit()
            await self.db.refresh(org)

        return OrganizationDetailOut.model_validate(org)

    async def list_members(self, ctx: OrgContext) -> list[MemberOut]:
        memberships = await self.orgs.list_members(organization_id=ctx.organization.id)
        return [_to_member_out(m) for m in memberships]

    async def add_member(
        self,
        *,
        ctx: OrgContext,
        email: str,
        role: OrgRole,
        ip_address: str | None = None,
    ) -> MemberOut:
        if role == OrgRole.OWNER and ctx.role != OrgRole.OWNER:
            raise AppError(
                code="INSUFFICIENT_ROLE",
                message="Only an organization owner can assign the owner role.",
                status_code=403,
            )

        target_user = await self.users.get_by_email(email)
        if target_user is None or not target_user.is_active:
            raise AppError(
                code="USER_NOT_FOUND",
                message="No active user account exists for this email address.",
                status_code=404,
            )

        existing = await self.orgs.get_membership(
            organization_id=ctx.organization.id,
            user_id=target_user.id,
        )
        if existing is not None:
            raise AppError(
                code="MEMBER_ALREADY_EXISTS",
                message="User is already a member of this organization.",
                status_code=409,
            )

        membership = await self.orgs.add_membership(
            organization_id=ctx.organization.id,
            user_id=target_user.id,
            role=role,
            invited_by=ctx.user.id,
        )
        await self.audit.record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="member.added",
            resource_type="org_membership",
            resource_id=membership.id,
            details={"target_user_id": str(target_user.id), "role": role.value},
            ip_address=ip_address,
        )
        await self.db.commit()

        loaded = await self.orgs.get_membership_by_id(
            organization_id=ctx.organization.id,
            member_id=membership.id,
        )
        assert loaded is not None
        return _to_member_out(loaded)

    async def update_member_role(
        self,
        *,
        ctx: OrgContext,
        member_id: UUID,
        new_role: OrgRole,
        ip_address: str | None = None,
    ) -> MemberOut:
        target = await self.orgs.get_membership_by_id(
            organization_id=ctx.organization.id,
            member_id=member_id,
        )
        if target is None:
            raise AppError(
                code="MEMBER_NOT_FOUND",
                message="Organization member not found.",
                status_code=404,
            )

        current_target_role = OrgRole(target.role)
        if (
            current_target_role == OrgRole.OWNER or new_role == OrgRole.OWNER
        ) and ctx.role != OrgRole.OWNER:
            raise AppError(
                code="INSUFFICIENT_ROLE",
                message="Only an organization owner can manage owner roles.",
                status_code=403,
            )

        if (
            current_target_role == OrgRole.OWNER
            and new_role != OrgRole.OWNER
            and await self.orgs.count_owners(organization_id=ctx.organization.id) <= 1
        ):
            raise AppError(
                code="LAST_OWNER_PROTECTED",
                message="Cannot demote the last owner of an organization.",
                status_code=409,
            )

        old_role = target.role
        target.role = new_role.value
        await self.audit.record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="member.role_changed",
            resource_type="org_membership",
            resource_id=target.id,
            details={"old_role": old_role, "new_role": new_role.value},
            ip_address=ip_address,
        )
        await self.db.commit()
        await self.db.refresh(target)
        return _to_member_out(target)

    async def remove_member(
        self,
        *,
        ctx: OrgContext,
        member_id: UUID,
        ip_address: str | None = None,
    ) -> None:
        target = await self.orgs.get_membership_by_id(
            organization_id=ctx.organization.id,
            member_id=member_id,
        )
        if target is None:
            raise AppError(
                code="MEMBER_NOT_FOUND",
                message="Organization member not found.",
                status_code=404,
            )

        target_role = OrgRole(target.role)
        if target_role == OrgRole.OWNER and ctx.role != OrgRole.OWNER:
            raise AppError(
                code="INSUFFICIENT_ROLE",
                message="Only an organization owner can remove an owner.",
                status_code=403,
            )

        if (
            target_role == OrgRole.OWNER
            and await self.orgs.count_owners(organization_id=ctx.organization.id) <= 1
        ):
            raise AppError(
                code="LAST_OWNER_PROTECTED",
                message="Cannot remove the last owner of an organization.",
                status_code=409,
            )

        target_user_id = target.user_id
        await self.orgs.delete_membership(target)
        await self.audit.record(
            organization_id=ctx.organization.id,
            actor_type=ActorType.USER,
            actor_id=ctx.user.id,
            action="member.removed",
            resource_type="org_membership",
            resource_id=member_id,
            details={"removed_user_id": str(target_user_id), "role": target_role.value},
            ip_address=ip_address,
        )
        await self.db.commit()
