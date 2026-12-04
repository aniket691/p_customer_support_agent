"""Consumer portal authentication.

Customers are separate from staff users. Each customer belongs to one
organization, authenticates with email + password, and receives a tenant-scoped
JWT (``type=customer``) that cannot be used on staff endpoints.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.security import (
    create_customer_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.models.audit_log import ActorType
from app.models.conversation import Customer
from app.models.organization import Organization
from app.repositories.customer_repository import CustomerRepository
from app.services.audit_service import AuditService


@dataclass(frozen=True)
class CustomerAuthResult:
    customer: Customer
    access_token: str
    expires_in: int


class CustomerAuthService:
    """Register, authenticate, and load consumer portal accounts."""

    def __init__(self, db: AsyncSession, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.customers = CustomerRepository(db)
        self.audit = AuditService(db)

    async def register(
        self,
        *,
        organization: Organization,
        email: str,
        password: str,
        name: str,
        ip_address: str | None = None,
    ) -> CustomerAuthResult:
        validate_password_strength(password)
        normalized = email.strip().lower()

        existing = await self.customers.get_by_email(
            organization_id=organization.id, email=normalized
        )
        if existing is not None:
            raise AppError(
                code="EMAIL_ALREADY_REGISTERED",
                message="An account with this email already exists for this support portal.",
                status_code=409,
            )

        customer = await self.customers.create(
            organization_id=organization.id,
            name=name,
            email=normalized,
        )
        customer.password_hash = hash_password(password)
        customer.is_active = True
        try:
            await self.db.flush()
        except IntegrityError as exc:
            await self.db.rollback()
            raise AppError(
                code="EMAIL_ALREADY_REGISTERED",
                message="An account with this email already exists for this support portal.",
                status_code=409,
            ) from exc

        await self.audit.record(
            organization_id=organization.id,
            actor_type=ActorType.CUSTOMER,
            actor_id=customer.id,
            action="customer.registered",
            resource_type="customer",
            resource_id=customer.id,
            details={"email": normalized, "via": "support_portal"},
            ip_address=ip_address,
        )

        token, expires_in = create_customer_token(
            customer_id=customer.id,
            organization_id=organization.id,
            settings=self.settings,
        )
        await self.db.commit()
        return CustomerAuthResult(customer=customer, access_token=token, expires_in=expires_in)

    async def login(
        self,
        *,
        organization: Organization,
        email: str,
        password: str,
    ) -> CustomerAuthResult:
        customer = await self.customers.get_by_email(
            organization_id=organization.id, email=email.strip().lower()
        )
        if (
            customer is None
            or not customer.is_active
            or not customer.password_hash
            or not verify_password(password, customer.password_hash)
        ):
            raise AppError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=401,
            )

        token, expires_in = create_customer_token(
            customer_id=customer.id,
            organization_id=organization.id,
            settings=self.settings,
        )
        await self.db.commit()
        return CustomerAuthResult(customer=customer, access_token=token, expires_in=expires_in)

    async def get_active_customer(
        self, *, organization_id: UUID, customer_id: UUID
    ) -> Customer | None:
        customer = await self.customers.get_by_id(
            organization_id=organization_id, customer_id=customer_id
        )
        if customer is None or not customer.is_active:
            return None
        return customer
