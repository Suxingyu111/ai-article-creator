"""新增 Stripe 支付记录

Revision ID: 20260521_0005
Revises: 20260521_0004
Create Date: 2026-05-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260521_0005"
down_revision: str | None = "20260521_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_records",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("subscription_id", sa.String(length=40)),
        sa.Column("membership_grant_id", sa.String(length=40)),
        sa.Column("plan", sa.String(length=32), nullable=False),
        sa.Column("billing_cycle", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("fulfillment_status", sa.String(length=32), nullable=False),
        sa.Column("stripe_customer_id", sa.String(length=255)),
        sa.Column("stripe_checkout_session_id", sa.String(length=255)),
        sa.Column("stripe_subscription_id", sa.String(length=255)),
        sa.Column("stripe_invoice_id", sa.String(length=255)),
        sa.Column("stripe_payment_intent_id", sa.String(length=255)),
        sa.Column("stripe_charge_id", sa.String(length=255)),
        sa.Column("stripe_price_id", sa.String(length=255)),
        sa.Column("stripe_product_id", sa.String(length=255)),
        sa.Column("amount_subtotal", sa.Integer()),
        sa.Column("amount_discount", sa.Integer()),
        sa.Column("amount_tax", sa.Integer()),
        sa.Column("amount_total", sa.Integer()),
        sa.Column("currency", sa.String(length=10)),
        sa.Column("period_start", sa.DateTime(timezone=True)),
        sa.Column("period_end", sa.DateTime(timezone=True)),
        sa.Column("checkout_expires_at", sa.DateTime(timezone=True)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("failed_at", sa.DateTime(timezone=True)),
        sa.Column("canceled_at", sa.DateTime(timezone=True)),
        sa.Column("refunded_at", sa.DateTime(timezone=True)),
        sa.Column("hosted_invoice_url", sa.String(length=1000)),
        sa.Column("invoice_pdf", sa.String(length=1000)),
        sa.Column("latest_stripe_event_id", sa.String(length=255)),
        sa.Column("failure_code", sa.String(length=120)),
        sa.Column("failure_message", sa.String(length=1000)),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["membership_grant_id"],
            ["membership_grants.id"],
            name=op.f("fk_payment_records_membership_grant_id_membership_grants"),
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_payment_records_subscription_id_subscriptions"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_payment_records_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_records")),
        sa.UniqueConstraint("order_no", name=op.f("uq_payment_records_order_no")),
        sa.UniqueConstraint(
            "stripe_checkout_session_id",
            name=op.f("uq_payment_records_stripe_checkout_session_id"),
        ),
        sa.UniqueConstraint(
            "stripe_invoice_id",
            name=op.f("uq_payment_records_stripe_invoice_id"),
        ),
        sa.UniqueConstraint(
            "stripe_payment_intent_id",
            name=op.f("uq_payment_records_stripe_payment_intent_id"),
        ),
    )
    op.create_index(op.f("ix_payment_records_fulfillment_status"), "payment_records", ["fulfillment_status"])
    op.create_index(op.f("ix_payment_records_membership_grant_id"), "payment_records", ["membership_grant_id"])
    op.create_index(op.f("ix_payment_records_status"), "payment_records", ["status"])
    op.create_index(op.f("ix_payment_records_stripe_charge_id"), "payment_records", ["stripe_charge_id"])
    op.create_index(op.f("ix_payment_records_stripe_customer_id"), "payment_records", ["stripe_customer_id"])
    op.create_index(op.f("ix_payment_records_stripe_subscription_id"), "payment_records", ["stripe_subscription_id"])
    op.create_index(op.f("ix_payment_records_subscription_id"), "payment_records", ["subscription_id"])
    op.create_index(op.f("ix_payment_records_user_id"), "payment_records", ["user_id"])
    op.create_index(
        "ix_payment_records_user_id_created_at",
        "payment_records",
        ["user_id", "created_at"],
    )

    with op.batch_alter_table("membership_grants") as batch_op:
        batch_op.create_unique_constraint(
            "uq_membership_grants_source_source_id",
            ["source", "source_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("membership_grants") as batch_op:
        batch_op.drop_constraint("uq_membership_grants_source_source_id", type_="unique")
    op.drop_index("ix_payment_records_user_id_created_at", table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_user_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_subscription_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_stripe_subscription_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_stripe_customer_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_stripe_charge_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_status"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_membership_grant_id"), table_name="payment_records")
    op.drop_index(op.f("ix_payment_records_fulfillment_status"), table_name="payment_records")
    op.drop_table("payment_records")
