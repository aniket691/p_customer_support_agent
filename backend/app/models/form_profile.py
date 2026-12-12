"""Per-organization form autofill profiles.

A profile maps stable field keys on a third-party site (for example a CRM or
helpdesk form) to values AegisSupport already knows, such as the customer's
email or the ticket subject. The browser extension sends the observed field
schema and receives suggested values; it never sends page contents.
"""

from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin


class FormProfile(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Named field-mapping profile for one external domain."""

    __tablename__ = "form_profiles"
    __table_args__ = (
        UniqueConstraint("organization_id", "domain", name="uq_form_profiles_org_domain"),
        Index("ix_form_profiles_org_created", "organization_id", "created_at"),
    )

    organization_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    field_mappings: Mapped[dict] = mapped_column(JSONType, nullable=False, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
