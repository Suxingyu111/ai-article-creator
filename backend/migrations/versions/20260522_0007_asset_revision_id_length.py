"""扩展素材调整记录主键长度

Revision ID: 20260522_0007
Revises: 20260522_0006
Create Date: 2026-05-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260522_0007"
down_revision: str | None = "20260522_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("asset_revisions") as batch_op:
        batch_op.alter_column(
            "id",
            existing_type=sa.String(length=40),
            type_=sa.String(length=48),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("asset_revisions") as batch_op:
        batch_op.alter_column(
            "id",
            existing_type=sa.String(length=48),
            type_=sa.String(length=40),
            existing_nullable=False,
        )
