from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Customer


class CustomerRepository:
    """Tenant-scoped data access for end-customers."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, *, organization_id: UUID, customer_id: UUID) -> Customer | None:
        stmt = select(Customer).where(
            Customer.organization_id == organization_id,
            Customer.id == customer_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_external_id(
        self, *, organization_id: UUID, external_id: str
    ) -> Customer | None:
        stmt = select(Customer).where(
            Customer.organization_id == organization_id,
            Customer.external_id == external_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, *, organization_id: UUID, email: str) -> Customer | None:
        stmt = select(Customer).where(
            Customer.organization_id == organization_id,
            Customer.email == email.strip().lower(),
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        organization_id: UUID,
        name: str = "Guest",
        email: str | None = None,
        external_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Customer:
        customer = Customer(
            organization_id=organization_id,
            name=name.strip() or "Guest",
            email=email.strip().lower() if email else None,
            external_id=external_id.strip() if external_id else None,
            metadata_=metadata or {},
        )
        self.session.add(customer)
        await self.session.flush()
        return customer
