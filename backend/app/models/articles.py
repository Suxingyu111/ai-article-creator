from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.identifiers import new_prefixed_id
from app.models.base import Base, TimestampMixin, utc_now
from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus


class Article(TimestampMixin, Base):
    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("article"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255))
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        default=ArticleStatus.draft.value,
        nullable=False,
    )
    current_version_id: Mapped[str | None] = mapped_column(String(40))


class ArticleVersion(Base):
    __tablename__ = "article_versions"

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("version"),
    )
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.id"), index=True, nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255))
    outline_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON)
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    content_markdown: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32),
        default=ArticleVersionStatus.draft.value,
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(String(40), default="system", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )


class ArticleAssistantOperation(Base):
    __tablename__ = "article_assistant_operations"

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("assist"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.id"), index=True, nullable=False)
    base_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("article_versions.id"),
        index=True,
    )
    applied_version_id: Mapped[str | None] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    instruction: Mapped[str | None] = mapped_column(Text)
    selection_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    request_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ready")
    risk_flags_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    usage_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class ArticleRun(TimestampMixin, Base):
    __tablename__ = "article_runs"

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("run"),
    )
    article_id: Mapped[str] = mapped_column(ForeignKey("articles.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=RunStatus.created.value, nullable=False)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    state_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    selected_title: Mapped[str | None] = mapped_column(String(255))
    approved_outline_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
