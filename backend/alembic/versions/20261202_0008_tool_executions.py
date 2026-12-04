"""Add tool execution ledger and scope tool slugs per organization.

Revision ID: 20261202_0008
Revises: 20261202_0007
Create Date: 2026-12-04 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261202_0008"
down_revision: str | Sequence[str] | None = "20261202_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    json_type = postgresql.JSONB(astext_type=sa.Text()) if is_postgres else sa.JSON()

    # Tool slugs are function identifiers inside one tenant, not globally.
    # SQLite cannot ALTER constraints, and its test schema is built from
    # metadata, so only apply the constraint change on PostgreSQL.
    if is_postgres:
        op.drop_index("ix_tools_slug", table_name="tools")
        op.create_unique_constraint(
            "uq_tools_org_slug",
            "tools",
            ["organization_id", "slug"],
        )
    op.add_column(
        "tools",
        sa.Column("auth_config_encrypted", sa.Text(), nullable=True),
    )

    op.create_table(
        "tool_executions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "organization_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "tool_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tools.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("agent_run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column(
            "input_payload",
            json_type,
            nullable=False,
            server_default=sa.text("'{}'::jsonb") if is_postgres else "{}",
        ),
        sa.Column("output_payload", json_type, nullable=True),
        sa.Column(
            "status",
            sa.String(length=25),
            nullable=False,
            server_default="running",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "executed_by_type",
            sa.String(length=20),
            nullable=False,
            server_default="ai",
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "organization_id",
            "idempotency_key",
            name="uq_tool_executions_org_idempotency",
        ),
    )
    op.create_index(
        "ix_tool_executions_org_created",
        "tool_executions",
        ["organization_id", "created_at"],
    )
    op.create_index(
        "ix_tool_executions_tool_created",
        "tool_executions",
        ["tool_id", "created_at"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    op.drop_index("ix_tool_executions_tool_created", table_name="tool_executions")
    op.drop_index("ix_tool_executions_org_created", table_name="tool_executions")
    op.drop_table("tool_executions")
    op.drop_column("tools", "auth_config_encrypted")
    if is_postgres:
        op.drop_constraint("uq_tools_org_slug", "tools", type_="unique")
        op.create_index("ix_tools_slug", "tools", ["slug"], unique=True)
