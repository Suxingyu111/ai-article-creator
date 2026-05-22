"""补齐智能体执行日志与统计字段

Revision ID: 20260522_0006
Revises: 20260521_0005
Create Date: 2026-05-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260522_0006"
down_revision: str | None = "20260521_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_execution_logs") as batch_op:
        batch_op.add_column(sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"))
        batch_op.add_column(sa.Column("start_time", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("end_time", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("provider", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("prompt_version", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("prompt_hash", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("prompt", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("input_data", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("output_data", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("metadata_json", sa.JSON(), nullable=True))

    op.execute("UPDATE agent_execution_logs SET start_time = created_at WHERE start_time IS NULL")

    op.create_index(
        "ix_agent_execution_logs_run_agent_attempt",
        "agent_execution_logs",
        ["run_id", "agent_name", "attempt"],
    )
    op.create_index(
        "ix_agent_execution_logs_run_status",
        "agent_execution_logs",
        ["run_id", "status"],
    )
    op.create_index(
        "ix_agent_execution_logs_agent_status_start",
        "agent_execution_logs",
        ["agent_name", "status", "start_time"],
    )
    op.create_index(
        "ix_agent_execution_logs_user_start",
        "agent_execution_logs",
        ["user_id", "start_time"],
    )
    op.create_index(
        "ix_agent_execution_logs_start_time",
        "agent_execution_logs",
        ["start_time"],
    )
    op.create_index(
        "ix_agent_execution_logs_error_code",
        "agent_execution_logs",
        ["error_code"],
    )
    op.create_index(
        op.f("ix_agent_execution_logs_provider"),
        "agent_execution_logs",
        ["provider"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_execution_logs_provider"), table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_error_code", table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_start_time", table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_user_start", table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_agent_status_start", table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_run_status", table_name="agent_execution_logs")
    op.drop_index("ix_agent_execution_logs_run_agent_attempt", table_name="agent_execution_logs")
    with op.batch_alter_table("agent_execution_logs") as batch_op:
        batch_op.drop_column("metadata_json")
        batch_op.drop_column("output_data")
        batch_op.drop_column("input_data")
        batch_op.drop_column("prompt")
        batch_op.drop_column("prompt_hash")
        batch_op.drop_column("prompt_version")
        batch_op.drop_column("provider")
        batch_op.drop_column("end_time")
        batch_op.drop_column("start_time")
        batch_op.drop_column("attempt")
