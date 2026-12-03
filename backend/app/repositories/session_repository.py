from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.user import UserSession


class SessionRepository:
    """Data access for user refresh-token session families."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        user_id: UUID,
        refresh_token_hash: str,
        expires_at: datetime,
        family_id: UUID | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> UserSession:
        record = UserSession(
            family_id=family_id or uuid4(),
            user_id=user_id,
            refresh_token_hash=refresh_token_hash,
            expires_at=expires_at,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_by_refresh_hash(self, refresh_token_hash: str) -> UserSession | None:
        stmt = select(UserSession).where(UserSession.refresh_token_hash == refresh_token_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def has_active_session_in_family(self, family_id: UUID) -> bool:
        now = utcnow()
        stmt = (
            select(UserSession.id)
            .where(
                UserSession.family_id == family_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none() is not None

    async def revoke_token(self, session_record: UserSession) -> None:
        session_record.revoked_at = utcnow()
        await self.session.flush()

    async def revoke_family(self, family_id: UUID) -> None:
        now = utcnow()
        stmt = (
            update(UserSession)
            .where(
                UserSession.family_id == family_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await self.session.execute(stmt)
        await self.session.flush()
