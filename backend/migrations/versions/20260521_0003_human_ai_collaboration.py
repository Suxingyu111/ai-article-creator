"""补充人机协作编辑助手与素材调整审计表

Revision ID: 20260521_0003
Revises: 20260519_0002
Create Date: 2026-05-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260521_0003"
down_revision: str | None = "20260519_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "article_assistant_operations",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("article_id", sa.String(length=40), nullable=False),
        sa.Column("base_version_id", sa.String(length=40), nullable=True),
        sa.Column("applied_version_id", sa.String(length=40), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=True),
        sa.Column("selection_json", sa.JSON(), nullable=False),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("risk_flags_json", sa.JSON(), nullable=False),
        sa.Column("usage_json", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_article_assistant_operations_article_id_articles"),
        ),
        sa.ForeignKeyConstraint(
            ["base_version_id"],
            ["article_versions.id"],
            name=op.f("fk_article_assistant_operations_base_version_id_article_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_article_assistant_operations_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_assistant_operations")),
    )
    op.create_index(
        op.f("ix_article_assistant_operations_article_id"),
        "article_assistant_operations",
        ["article_id"],
    )
    op.create_index(
        op.f("ix_article_assistant_operations_applied_version_id"),
        "article_assistant_operations",
        ["applied_version_id"],
    )
    op.create_index(
        op.f("ix_article_assistant_operations_base_version_id"),
        "article_assistant_operations",
        ["base_version_id"],
    )
    op.create_index(
        op.f("ix_article_assistant_operations_user_id"),
        "article_assistant_operations",
        ["user_id"],
    )

    op.create_table(
        "asset_revisions",
        sa.Column("id", sa.String(length=48), nullable=False),
        sa.Column("user_id", sa.String(length=40), nullable=False),
        sa.Column("article_id", sa.String(length=40), nullable=False),
        sa.Column("base_version_id", sa.String(length=40), nullable=True),
        sa.Column("source_asset_id", sa.String(length=40), nullable=False),
        sa.Column("new_asset_id", sa.String(length=40), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=True),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("usage_json", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["articles.id"],
            name=op.f("fk_asset_revisions_article_id_articles"),
        ),
        sa.ForeignKeyConstraint(
            ["source_asset_id"],
            ["assets.id"],
            name=op.f("fk_asset_revisions_source_asset_id_assets"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_asset_revisions_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_asset_revisions")),
    )
    op.create_index(op.f("ix_asset_revisions_article_id"), "asset_revisions", ["article_id"])
    op.create_index(
        op.f("ix_asset_revisions_base_version_id"),
        "asset_revisions",
        ["base_version_id"],
    )
    op.create_index(op.f("ix_asset_revisions_new_asset_id"), "asset_revisions", ["new_asset_id"])
    op.create_index(
        op.f("ix_asset_revisions_source_asset_id"),
        "asset_revisions",
        ["source_asset_id"],
    )
    op.create_index(op.f("ix_asset_revisions_user_id"), "asset_revisions", ["user_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_asset_revisions_user_id"), table_name="asset_revisions")
    op.drop_index(op.f("ix_asset_revisions_source_asset_id"), table_name="asset_revisions")
    op.drop_index(op.f("ix_asset_revisions_new_asset_id"), table_name="asset_revisions")
    op.drop_index(op.f("ix_asset_revisions_base_version_id"), table_name="asset_revisions")
    op.drop_index(op.f("ix_asset_revisions_article_id"), table_name="asset_revisions")
    op.drop_table("asset_revisions")

    op.drop_index(
        op.f("ix_article_assistant_operations_user_id"),
        table_name="article_assistant_operations",
    )
    op.drop_index(
        op.f("ix_article_assistant_operations_base_version_id"),
        table_name="article_assistant_operations",
    )
    op.drop_index(
        op.f("ix_article_assistant_operations_applied_version_id"),
        table_name="article_assistant_operations",
    )
    op.drop_index(
        op.f("ix_article_assistant_operations_article_id"),
        table_name="article_assistant_operations",
    )
    op.drop_table("article_assistant_operations")
