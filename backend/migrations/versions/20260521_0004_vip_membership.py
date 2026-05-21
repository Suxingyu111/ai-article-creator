"""补充 VIP 会员授权、用量和 Stripe 字段

Revision ID: 20260521_0004
Revises: 20260521_0003
Create Date: 2026-05-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260521_0004"
down_revision: str | None = "20260521_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("subscriptions") as batch_op:
        batch_op.add_column(sa.Column("billing_cycle", sa.String(length=32)))
        batch_op.add_column(
            sa.Column("source", sa.String(length=40), nullable=False, server_default="internal")
        )
        batch_op.add_column(sa.Column("stripe_price_id", sa.String(length=255)))
        batch_op.add_column(sa.Column("stripe_product_id", sa.String(length=255)))
        batch_op.add_column(sa.Column("stripe_checkout_session_id", sa.String(length=255)))
        batch_op.add_column(
            sa.Column(
                "cancel_at_period_end",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(sa.Column("ended_at", sa.DateTime(timezone=True)))
        batch_op.add_column(sa.Column("lifetime_granted_at", sa.DateTime(timezone=True)))
        batch_op.add_column(sa.Column("admin_note", sa.String(length=500)))
        batch_op.create_index(
            op.f("ix_subscriptions_stripe_checkout_session_id"),
            ["stripe_checkout_session_id"],
            unique=False,
        )

    op.create_table(
        "membership_grants",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("plan", sa.String(length=32), nullable=False),
        sa.Column("billing_cycle", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=40), nullable=False),
        sa.Column("source_id", sa.String(length=255)),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_reason", sa.String(length=500)),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_membership_grants_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_grants")),
    )
    op.create_index(op.f("ix_membership_grants_ends_at"), "membership_grants", ["ends_at"])
    op.create_index(
        op.f("ix_membership_grants_revoked_at"),
        "membership_grants",
        ["revoked_at"],
    )
    op.create_index(
        op.f("ix_membership_grants_source_id"),
        "membership_grants",
        ["source_id"],
    )
    op.create_index(op.f("ix_membership_grants_user_id"), "membership_grants", ["user_id"])

    op.create_table(
        "membership_usage_events",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("membership_tier", sa.String(length=32), nullable=False),
        sa.Column("usage_type", sa.String(length=80), nullable=False),
        sa.Column("provider", sa.String(length=80)),
        sa.Column("run_id", sa.String(length=40)),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(10, 6)),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["article_runs.id"],
            name=op.f("fk_membership_usage_events_run_id_article_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_membership_usage_events_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_membership_usage_events")),
    )
    op.create_index(
        op.f("ix_membership_usage_events_membership_tier"),
        "membership_usage_events",
        ["membership_tier"],
    )
    op.create_index(
        op.f("ix_membership_usage_events_provider"),
        "membership_usage_events",
        ["provider"],
    )
    op.create_index(
        op.f("ix_membership_usage_events_run_id"),
        "membership_usage_events",
        ["run_id"],
    )
    op.create_index(
        op.f("ix_membership_usage_events_usage_type"),
        "membership_usage_events",
        ["usage_type"],
    )
    op.create_index(
        op.f("ix_membership_usage_events_user_id"),
        "membership_usage_events",
        ["user_id"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_membership_usage_events_user_id"), table_name="membership_usage_events")
    op.drop_index(
        op.f("ix_membership_usage_events_usage_type"),
        table_name="membership_usage_events",
    )
    op.drop_index(op.f("ix_membership_usage_events_run_id"), table_name="membership_usage_events")
    op.drop_index(
        op.f("ix_membership_usage_events_provider"),
        table_name="membership_usage_events",
    )
    op.drop_index(
        op.f("ix_membership_usage_events_membership_tier"),
        table_name="membership_usage_events",
    )
    op.drop_table("membership_usage_events")

    op.drop_index(op.f("ix_membership_grants_user_id"), table_name="membership_grants")
    op.drop_index(op.f("ix_membership_grants_source_id"), table_name="membership_grants")
    op.drop_index(op.f("ix_membership_grants_revoked_at"), table_name="membership_grants")
    op.drop_index(op.f("ix_membership_grants_ends_at"), table_name="membership_grants")
    op.drop_table("membership_grants")

    with op.batch_alter_table("subscriptions") as batch_op:
        batch_op.drop_index(op.f("ix_subscriptions_stripe_checkout_session_id"))
        batch_op.drop_column("admin_note")
        batch_op.drop_column("lifetime_granted_at")
        batch_op.drop_column("ended_at")
        batch_op.drop_column("cancel_at_period_end")
        batch_op.drop_column("stripe_checkout_session_id")
        batch_op.drop_column("stripe_product_id")
        batch_op.drop_column("stripe_price_id")
        batch_op.drop_column("source")
        batch_op.drop_column("billing_cycle")
