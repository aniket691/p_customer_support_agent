"""Add form autofill profiles.

Revision ID: 20261212_0011
Revises: 20261202_0010
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0011"
down_revision: str | Sequence[str] | None = "20261202_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_postgres else sa.JSON()

    op.create_table(
        "form_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("field_mappings", json_type, nullable=False, server_default="{}"),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint("organization_id", "domain", name="uq_form_profiles_org_domain"),
    )
    op.create_index("ix_form_profiles_organization_id", "form_profiles", ["organization_id"])
    op.create_index("ix_form_profiles_domain", "form_profiles", ["domain"])
    op.create_index(
        "ix_form_profiles_org_created",
        "form_profiles",
        ["organization_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_form_profiles_org_created", table_name="form_profiles")
    op.drop_index("ix_form_profiles_domain", table_name="form_profiles")
    op.drop_index("ix_form_profiles_organization_id", table_name="form_profiles")
    op.drop_table("form_profiles")
