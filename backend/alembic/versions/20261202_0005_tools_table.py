"""Add tools table for tool registry.

Revision ID: 20261202_0005
Revises: 20261202_0004
Create Date: 2026-12-02 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261202_0005"
down_revision: str | Sequence[str] | None = "20261202_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_postgres else sa.JSON()

    op.create_table(
        "tools",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "tool_type",
            sa.String(length=20),
            nullable=False,
        ),
        sa.Column(
            "endpoint_url",
            sa.String(length=500),
            nullable=True,
        ),
        sa.Column(
            "http_method",
            sa.String(length=10),
            nullable=True,
        ),
        sa.Column(
            "input_schema",
            json_type,
            nullable=False,
        ),
        sa.Column(
            "output_schema",
            sa.String(length=500),
            nullable=True,
        ),
        sa.Column(
            "required_permission",
            sa.String(length=80),
            nullable=False,
            server_default="tools:execute",
        ),
        sa.Column(
            "risk_level",
            sa.String(length=10),
            nullable=False,
            server_default="low",
        ),
        sa.Column(
            "requires_approval",
            sa.Boolean(),
            nullable=False,
            server_default="false",
        ),
        sa.Column(
            "timeout_ms",
            sa.Integer(),
            nullable=False,
            server_default="5000",
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean(),
            nullable=False,
            server_default="true",
        ),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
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
    )
    op.create_index("ix_tools_organization_id", "tools", ["organization_id"])
    op.create_index("ix_tools_slug", "tools", ["slug"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_tools_slug", table_name="tools")
    op.drop_index("ix_tools_organization_id", table_name="tools")
    op.drop_table("tools")
