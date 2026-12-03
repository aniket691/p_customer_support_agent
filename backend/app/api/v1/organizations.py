from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import OrgContext, get_current_user, require_org_membership
from app.db.session import get_db_session
from app.models.organization import OrgRole
from app.models.user import User
from app.schemas.organization import (
    MemberAddRequest,
    MemberOut,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrganizationDetailOut,
    OrganizationDetailWithRoleOut,
    OrganizationUpdateRequest,
)
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/organizations", tags=["organizations"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "",
    response_model=OrganizationDetailWithRoleOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_organization(
    body: OrganizationCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> OrganizationDetailWithRoleOut:
    return await OrganizationService(db).create_organization(
        user_id=current_user.id,
        name=body.name,
        requested_slug=body.slug,
        ip_address=_client_ip(request),
    )


@router.get("", response_model=list[OrganizationDetailWithRoleOut])
async def list_organizations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> list[OrganizationDetailWithRoleOut]:
    return await OrganizationService(db).list_organizations(current_user.id)


@router.get("/{org_id}", response_model=OrganizationDetailOut)
async def get_organization(
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> OrganizationDetailOut:
    return await OrganizationService(db).get_organization(ctx)


@router.patch("/{org_id}", response_model=OrganizationDetailOut)
async def update_organization(
    body: OrganizationUpdateRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.OWNER)),
    db: AsyncSession = Depends(get_db_session),
) -> OrganizationDetailOut:
    return await OrganizationService(db).update_organization(
        ctx=ctx,
        payload=body,
        ip_address=_client_ip(request),
    )


@router.get("/{org_id}/members", response_model=list[MemberOut])
async def list_members(
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[MemberOut]:
    return await OrganizationService(db).list_members(ctx)


@router.post(
    "/{org_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    body: MemberAddRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> MemberOut:
    return await OrganizationService(db).add_member(
        ctx=ctx,
        email=body.email,
        role=body.role,
        ip_address=_client_ip(request),
    )


@router.patch("/{org_id}/members/{member_id}", response_model=MemberOut)
async def update_member_role(
    member_id: UUID,
    body: MemberRoleUpdateRequest,
    request: Request,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> MemberOut:
    return await OrganizationService(db).update_member_role(
        ctx=ctx,
        member_id=member_id,
        new_role=body.role,
        ip_address=_client_ip(request),
    )


@router.delete("/{org_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    member_id: UUID,
    request: Request,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> Response:
    await OrganizationService(db).remove_member(
        ctx=ctx,
        member_id=member_id,
        ip_address=_client_ip(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
