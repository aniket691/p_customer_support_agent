import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    validate_password_strength,
    verify_password,
)
from app.core.slugs import generate_unique_org_slug
from app.db.base import utcnow
from app.models.audit_log import ActorType
from app.models.organization import OrgRole
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    LoginResponse,
    MembershipSummaryOut,
    MeResponse,
    OrganizationWithRoleOut,
    RefreshResponse,
    RegisterResponse,
    UserOut,
)
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


@dataclass(frozen=True)
class AuthTokensResult:
    payload: RegisterResponse | LoginResponse | RefreshResponse
    refresh_token: str


class AuthService:
    """Business logic for user registration, login, session rotation, and logout."""

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.orgs = OrganizationRepository(db)
        self.audit = AuditService(db)

    async def _issue_session_tokens(
        self,
        *,
        user: User,
        family_id: UUID | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[str, int, str]:
        raw_refresh = generate_refresh_token()
        refresh_hash = hash_refresh_token(raw_refresh)
        expires_at = utcnow() + timedelta(days=self.settings.refresh_token_expire_days)

        session_record = await self.sessions.create(
            user_id=user.id,
            refresh_token_hash=refresh_hash,
            expires_at=expires_at,
            family_id=family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        access_token, expires_in = create_access_token(
            user_id=user.id,
            session_family_id=session_record.family_id,
            settings=self.settings,
        )
        return access_token, expires_in, raw_refresh

    async def register(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        organization_name: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        validate_password_strength(password)

        existing = await self.users.get_by_email(email)
        if existing is not None:
            raise AppError(
                code="EMAIL_ALREADY_REGISTERED",
                message="An account with this email already exists.",
                status_code=409,
            )

        password_hash = hash_password(password)
        user = await self.users.create(
            email=email,
            password_hash=password_hash,
            full_name=full_name,
        )
        slug = await generate_unique_org_slug(self.orgs, preferred=organization_name)
        org = await self.orgs.create(name=organization_name, slug=slug)
        await self.orgs.add_membership(
            organization_id=org.id,
            user_id=user.id,
            role=OrgRole.OWNER,
        )
        await self.audit.record(
            organization_id=org.id,
            actor_type=ActorType.USER,
            actor_id=user.id,
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            details={"name": org.name, "slug": org.slug, "via": "register"},
            ip_address=ip_address,
        )

        access_token, _expires_in, raw_refresh = await self._issue_session_tokens(
            user=user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.db.commit()

        response_payload = RegisterResponse(
            user=UserOut.model_validate(user),
            organization=OrganizationWithRoleOut(
                id=org.id,
                name=org.name,
                slug=org.slug,
                status=org.status,
                role=OrgRole.OWNER.value,
            ),
            access_token=access_token,
        )
        return AuthTokensResult(payload=response_payload, refresh_token=raw_refresh)

    async def login(
        self,
        *,
        email: str,
        password: str,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        user = await self.users.get_by_email(email)
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            raise AppError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        access_token, _expires_in, raw_refresh = await self._issue_session_tokens(
            user=user,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.db.commit()

        orgs = [
            OrganizationWithRoleOut(
                id=m.organization.id,
                name=m.organization.name,
                slug=m.organization.slug,
                status=m.organization.status,
                role=m.role,
            )
            for m in user.memberships
        ]
        response_payload = LoginResponse(
            user=UserOut.model_validate(user),
            organizations=orgs,
            access_token=access_token,
        )
        return AuthTokensResult(payload=response_payload, refresh_token=raw_refresh)

    async def refresh(
        self,
        *,
        raw_refresh_token: str | None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> AuthTokensResult:
        if not raw_refresh_token:
            raise AppError(
                code="MISSING_REFRESH_TOKEN",
                message="Refresh token cookie is required.",
                status_code=401,
            )

        token_hash = hash_refresh_token(raw_refresh_token)
        session_record = await self.sessions.get_by_refresh_hash(token_hash)
        if session_record is None:
            raise AppError(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token is invalid.",
                status_code=401,
            )

        if session_record.revoked_at is not None:
            logger.warning(
                "Refresh token reuse detected for user=%s family=%s; revoking family",
                session_record.user_id,
                session_record.family_id,
            )
            await self.sessions.revoke_family(session_record.family_id)
            await self.db.commit()
            raise AppError(
                code="SESSION_REVOKED",
                message="Session has been revoked due to token reuse.",
                status_code=401,
            )

        if _as_utc(session_record.expires_at) <= utcnow():
            await self.sessions.revoke_token(session_record)
            await self.db.commit()
            raise AppError(
                code="REFRESH_TOKEN_EXPIRED",
                message="Refresh token has expired.",
                status_code=401,
            )

        user = await self.users.get_by_id(session_record.user_id)
        if user is None or not user.is_active:
            await self.sessions.revoke_family(session_record.family_id)
            await self.db.commit()
            raise AppError(
                code="USER_INACTIVE",
                message="User account is inactive.",
                status_code=401,
            )

        await self.sessions.revoke_token(session_record)
        access_token, expires_in, new_raw_refresh = await self._issue_session_tokens(
            user=user,
            family_id=session_record.family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self.db.commit()

        return AuthTokensResult(
            payload=RefreshResponse(access_token=access_token, expires_in=expires_in),
            refresh_token=new_raw_refresh,
        )

    async def logout(
        self,
        *,
        raw_refresh_token: str | None,
        bearer_token: str | None,
    ) -> None:
        family_id: UUID | None = None

        if raw_refresh_token:
            session_record = await self.sessions.get_by_refresh_hash(
                hash_refresh_token(raw_refresh_token)
            )
            if session_record is not None:
                family_id = session_record.family_id

        if family_id is None and bearer_token:
            try:
                payload = decode_access_token(bearer_token, self.settings)
                family_id = UUID(payload["sid"])
            except (AppError, KeyError, ValueError):
                family_id = None

        if family_id is not None:
            await self.sessions.revoke_family(family_id)
            await self.db.commit()

    async def get_me(self, user_id: UUID) -> MeResponse:
        user = await self.users.get_by_id_with_memberships(user_id)
        if user is None or not user.is_active:
            raise AppError(
                code="UNAUTHORIZED",
                message="Authenticated user not found.",
                status_code=401,
            )

        memberships = [
            MembershipSummaryOut(
                organization_id=m.organization.id,
                organization_name=m.organization.name,
                organization_slug=m.organization.slug,
                role=m.role,
            )
            for m in user.memberships
        ]
        return MeResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            memberships=memberships,
        )
