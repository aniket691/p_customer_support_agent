"""Allow approval requests without a conversation (admin tester runs).

Revision ID: 20261202_0009
Revises: 20261202_0008
Create Date: 2026-12-04 00:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261202_0009"
down_revision: str | Sequence[str] | None = "20261202_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "approval_requests",
            "conversation_id",
            existing_type=None,
            nullable=True,
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "approval_requests",
            "conversation_id",
            existing_type=None,
            nullable=False,
        )
