from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.identifiers import new_prefixed_id
from app.models.base import Base, TimestampMixin, utc_now


class AgentExecutionLog(TimestampMixin, Base):
    __tablename__ = "agent_execution_logs"
    __table_args__ = (
        Index("ix_agent_execution_logs_run_agent_attempt", "run_id", "agent_name", "attempt"),
        Index("ix_agent_execution_logs_run_status", "run_id", "status"),
        Index(
            "ix_agent_execution_logs_agent_status_start",
            "agent_name",
            "status",
            "start_time",
        ),
        Index("ix_agent_execution_logs_user_start", "user_id", "start_time"),
        Index("ix_agent_execution_logs_start_time", "start_time"),
        Index("ix_agent_execution_logs_error_code", "error_code"),
    )

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("aglog"),
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("article_runs.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    agent_name: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    node_name: Mapped[str] = mapped_column(String(120), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    input_summary: Mapped[str | None] = mapped_column(Text)
    output_summary: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(120))
    provider: Mapped[str | None] = mapped_column(String(80), index=True)
    prompt_version: Mapped[str | None] = mapped_column(String(120))
    prompt_hash: Mapped[str | None] = mapped_column(String(128))
    prompt: Mapped[str | None] = mapped_column(Text)
    input_data: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON)
    output_data: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict)
