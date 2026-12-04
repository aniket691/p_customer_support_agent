from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import Depends, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.security import decode_access_token, decode_customer_token
from app.db.session import get_db_session
from app.models.conversation import Customer
from app.models.organization import Organization, OrgMembership, OrgRole
from app.models.user import User
from app.repositories.customer_repository import CustomerRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository

_bearer_scheme = HTTPBearer(auto_error=False)

ORG_ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.VIEWER: 1,
    OrgRole.AGENT: 2,
    OrgRole.ADMIN: 3,
    OrgRole.OWNER: 4,
}


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization: Organization
    membership: OrgMembership
    role: OrgRole


@dataclass(frozen=True)
class CustomerContext:
    customer: Customer
    organization: Organization


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> User:
    """Resolve and validate the authenticated active user and active session family."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="UNAUTHORIZED",
            message="Authentication credentials were not provided.",
            status_code=401,
        )

    payload = decode_access_token(credentials.credentials, settings)
    try:
        user_id = UUID(payload["sub"])
        family_id = UUID(payload["sid"])
    except (KeyError, ValueError) as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Malformed token claims.",
            status_code=401,
        ) from exc

    session_repo = SessionRepository(db)
    if not await session_repo.has_active_session_in_family(family_id):
        raise AppError(
            code="SESSION_REVOKED",
            message="Session has been revoked or expired.",
            status_code=401,
        )

    user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        raise AppError(
            code="UNAUTHORIZED",
            message="User account is inactive or missing.",
            status_code=401,
        )
    return user


def require_org_membership(
    min_role: OrgRole = OrgRole.VIEWER,
) -> Callable[..., Coroutine[Any, Any, OrgContext]]:
    """FastAPI dependency enforcing tenant membership and minimum organization RBAC role."""

    async def dependency(
        org_id: UUID = Path(...),
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db_session),
    ) -> OrgContext:
        org_repo = OrganizationRepository(db)
        membership = await org_repo.get_membership(
            organization_id=org_id,
            user_id=current_user.id,
        )
        if membership is None or membership.organization is None:
            raise AppError(
                code="FORBIDDEN",
                message="You do not have access to this organization.",
                status_code=403,
            )

        role = OrgRole(membership.role)
        if ORG_ROLE_RANK[role] < ORG_ROLE_RANK[min_role]:
            raise AppError(
                code="INSUFFICIENT_ROLE",
                message="You do not have sufficient permissions for this action.",
                status_code=403,
            )

        return OrgContext(
            user=current_user,
            organization=membership.organization,
            membership=membership,
            role=role,
        )

    return dependency


async def get_org_context_by_slug(
    org_slug: str = Path(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> OrgContext:
    """Resolve an organization by public slug and enforce membership.

    Portal routes use the slug instead of an internal UUID, but tenant
    isolation is still enforced through the same membership check.
    """
    org_repo = OrganizationRepository(db)
    organization = await org_repo.get_by_slug(org_slug)
    if organization is None:
        raise AppError(
            code="ORGANIZATION_NOT_FOUND",
            message="Organization not found.",
            status_code=404,
        )

    membership = await org_repo.get_membership(
        organization_id=organization.id,
        user_id=current_user.id,
    )
    if membership is None:
        raise AppError(
            code="FORBIDDEN",
            message="You do not have access to this organization.",
            status_code=403,
        )

    return OrgContext(
        user=current_user,
        organization=organization,
        membership=membership,
        role=OrgRole(membership.role),
    )


async def get_customer_context(
    org_slug: str = Path(...),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> CustomerContext:
    """Resolve a consumer portal session scoped to one organization slug.

    The JWT must be a customer token (``type=customer``) whose ``org_id`` claim
    matches the organization in the path. Staff access tokens are rejected.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            code="CUSTOMER_AUTH_REQUIRED",
            message="Sign in to the support portal to continue.",
            status_code=401,
        )

    payload = decode_customer_token(credentials.credentials, settings)
    try:
        customer_id = UUID(payload["sub"])
        token_org_id = UUID(payload["org_id"])
    except (KeyError, ValueError) as exc:
        raise AppError(
            code="INVALID_CUSTOMER_TOKEN",
            message="Malformed customer session token.",
            status_code=401,
        ) from exc

    organization = await OrganizationRepository(db).get_by_slug(org_slug)
    if organization is None or organization.id != token_org_id:
        raise AppError(
            code="INVALID_CUSTOMER_TOKEN",
            message="This session is not valid for this support portal.",
            status_code=401,
        )

    customer = await CustomerRepository(db).get_by_id(
        organization_id=organization.id, customer_id=customer_id
    )
    if customer is None or not customer.is_active:
        raise AppError(
            code="CUSTOMER_INACTIVE",
            message="This customer account is inactive.",
            status_code=401,
        )

    return CustomerContext(customer=customer, organization=organization)
