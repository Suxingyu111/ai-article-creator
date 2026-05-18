"""初始化后端核心数据表

Revision ID: 20260518_0001
Revises:
Create Date: 2026-05-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260518_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=120), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=False)

    op.create_table(
        "articles",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_version_id", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_articles_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_articles")),
    )
    op.create_index(op.f("ix_articles_user_id"), "articles", ["user_id"], unique=False)

    op.create_table(
        "article_versions",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("article_id", sa.String(length=40), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("outline_json", sa.JSON(), nullable=True),
        sa.Column("content_json", sa.JSON(), nullable=True),
        sa.Column("content_markdown", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_by", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_article_versions_article_id_articles"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_versions")),
    )
    op.create_index(
        op.f("ix_article_versions_article_id"),
        "article_versions",
        ["article_id"],
        unique=False,
    )

    op.create_table(
        "article_runs",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("article_id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_json", sa.JSON(), nullable=False),
        sa.Column("state_json", sa.JSON(), nullable=False),
        sa.Column("selected_title", sa.String(length=255), nullable=True),
        sa.Column("approved_outline_json", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_article_runs_article_id_articles"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_article_runs_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_runs")),
    )
    op.create_index(
        op.f("ix_article_runs_article_id"), "article_runs", ["article_id"], unique=False
    )
    op.create_index(op.f("ix_article_runs_user_id"), "article_runs", ["user_id"], unique=False)

    op.create_table(
        "article_run_events",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("run_id", sa.String(length=40), nullable=False),
        sa.Column("event", sa.String(length=80), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("data_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["article_runs.id"],
            name=op.f("fk_article_run_events_run_id_article_runs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_run_events")),
    )
    op.create_index(
        op.f("ix_article_run_events_event"),
        "article_run_events",
        ["event"],
        unique=False,
    )
    op.create_index(
        op.f("ix_article_run_events_run_id"),
        "article_run_events",
        ["run_id"],
        unique=False,
    )

    op.create_table(
        "assets",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("article_id", sa.String(length=40), nullable=True),
        sa.Column("run_id", sa.String(length=40), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("asset_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("prompt", sa.String(length=1000), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("author_name", sa.String(length=255), nullable=True),
        sa.Column("author_url", sa.String(length=1000), nullable=True),
        sa.Column("storage_url", sa.String(length=1000), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"], ["articles.id"], name=op.f("fk_assets_article_id_articles")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["article_runs.id"], name=op.f("fk_assets_run_id_article_runs")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_assets_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assets")),
    )
    op.create_index(op.f("ix_assets_article_id"), "assets", ["article_id"], unique=False)
    op.create_index(op.f("ix_assets_provider"), "assets", ["provider"], unique=False)
    op.create_index(op.f("ix_assets_run_id"), "assets", ["run_id"], unique=False)
    op.create_index(op.f("ix_assets_user_id"), "assets", ["user_id"], unique=False)

    op.create_table(
        "subscriptions",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("stripe_customer_id", sa.String(length=255), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(length=255), nullable=True),
        sa.Column("plan", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_subscriptions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscriptions")),
        sa.UniqueConstraint(
            "stripe_subscription_id",
            name=op.f("uq_subscriptions_stripe_subscription_id"),
        ),
    )
    op.create_index(
        op.f("ix_subscriptions_stripe_customer_id"),
        "subscriptions",
        ["stripe_customer_id"],
        unique=False,
    )
    op.create_index(op.f("ix_subscriptions_user_id"), "subscriptions", ["user_id"], unique=False)

    op.create_table(
        "user_entitlements",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("lookup_key", sa.String(length=120), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_entitlements_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_entitlements")),
    )
    op.create_index(
        op.f("ix_user_entitlements_lookup_key"),
        "user_entitlements",
        ["lookup_key"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_entitlements_user_id"),
        "user_entitlements",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "quota_balances",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("quota_type", sa.String(length=80), nullable=False),
        sa.Column("period", sa.String(length=20), nullable=False),
        sa.Column("limit_value", sa.Integer(), nullable=False),
        sa.Column("used_value", sa.Integer(), nullable=False),
        sa.Column("remaining_value", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_quota_balances_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quota_balances")),
    )
    op.create_index(op.f("ix_quota_balances_period"), "quota_balances", ["period"], unique=False)
    op.create_index(
        op.f("ix_quota_balances_quota_type"), "quota_balances", ["quota_type"], unique=False
    )
    op.create_index(op.f("ix_quota_balances_user_id"), "quota_balances", ["user_id"], unique=False)

    op.create_table(
        "quota_transactions",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("quota_type", sa.String(length=80), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=40), nullable=True),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["article_runs.id"],
            name=op.f("fk_quota_transactions_run_id_article_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_quota_transactions_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quota_transactions")),
        sa.UniqueConstraint(
            "idempotency_key",
            name=op.f("uq_quota_transactions_idempotency_key"),
        ),
    )
    op.create_index(
        op.f("ix_quota_transactions_quota_type"), "quota_transactions", ["quota_type"], unique=False
    )
    op.create_index(
        op.f("ix_quota_transactions_run_id"), "quota_transactions", ["run_id"], unique=False
    )
    op.create_index(
        op.f("ix_quota_transactions_user_id"), "quota_transactions", ["user_id"], unique=False
    )

    op.create_table(
        "agent_execution_logs",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("run_id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("agent_name", sa.String(length=80), nullable=False),
        sa.Column("node_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_summary", sa.Text(), nullable=True),
        sa.Column("output_summary", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(10, 6), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["article_runs.id"],
            name=op.f("fk_agent_execution_logs_run_id_article_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_agent_execution_logs_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_execution_logs")),
    )
    op.create_index(
        op.f("ix_agent_execution_logs_agent_name"),
        "agent_execution_logs",
        ["agent_name"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_logs_run_id"),
        "agent_execution_logs",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_logs_status"),
        "agent_execution_logs",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_agent_execution_logs_user_id"),
        "agent_execution_logs",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "stripe_events",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("processed", sa.Boolean(), nullable=False),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stripe_events")),
    )
    op.create_index(
        op.f("ix_stripe_events_event_type"), "stripe_events", ["event_type"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_stripe_events_event_type"), table_name="stripe_events")
    op.drop_table("stripe_events")
    op.drop_index(op.f("ix_agent_execution_logs_user_id"), table_name="agent_execution_logs")
    op.drop_index(op.f("ix_agent_execution_logs_status"), table_name="agent_execution_logs")
    op.drop_index(op.f("ix_agent_execution_logs_run_id"), table_name="agent_execution_logs")
    op.drop_index(op.f("ix_agent_execution_logs_agent_name"), table_name="agent_execution_logs")
    op.drop_table("agent_execution_logs")
    op.drop_index(op.f("ix_quota_transactions_user_id"), table_name="quota_transactions")
    op.drop_index(op.f("ix_quota_transactions_run_id"), table_name="quota_transactions")
    op.drop_index(op.f("ix_quota_transactions_quota_type"), table_name="quota_transactions")
    op.drop_table("quota_transactions")
    op.drop_index(op.f("ix_quota_balances_user_id"), table_name="quota_balances")
    op.drop_index(op.f("ix_quota_balances_quota_type"), table_name="quota_balances")
    op.drop_index(op.f("ix_quota_balances_period"), table_name="quota_balances")
    op.drop_table("quota_balances")
    op.drop_index(op.f("ix_user_entitlements_user_id"), table_name="user_entitlements")
    op.drop_index(op.f("ix_user_entitlements_lookup_key"), table_name="user_entitlements")
    op.drop_table("user_entitlements")
    op.drop_index(op.f("ix_subscriptions_user_id"), table_name="subscriptions")
    op.drop_index(op.f("ix_subscriptions_stripe_customer_id"), table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_index(op.f("ix_assets_user_id"), table_name="assets")
    op.drop_index(op.f("ix_assets_run_id"), table_name="assets")
    op.drop_index(op.f("ix_assets_provider"), table_name="assets")
    op.drop_index(op.f("ix_assets_article_id"), table_name="assets")
    op.drop_table("assets")
    op.drop_index(op.f("ix_article_run_events_run_id"), table_name="article_run_events")
    op.drop_index(op.f("ix_article_run_events_event"), table_name="article_run_events")
    op.drop_table("article_run_events")
    op.drop_index(op.f("ix_article_runs_user_id"), table_name="article_runs")
    op.drop_index(op.f("ix_article_runs_article_id"), table_name="article_runs")
    op.drop_table("article_runs")
    op.drop_index(op.f("ix_article_versions_article_id"), table_name="article_versions")
    op.drop_table("article_versions")
    op.drop_index(op.f("ix_articles_user_id"), table_name="articles")
    op.drop_table("articles")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")
