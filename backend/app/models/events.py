from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.identifiers import new_prefixed_id
from app.models.base import Base, TimestampMixin


class RunEvent(TimestampMixin, Base):
    __tablename__ = "article_run_events"

    id: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
        default=lambda: new_prefixed_id("evt"),
    )
    run_id: Mapped[str] = mapped_column(ForeignKey("article_runs.id"), index=True, nullable=False)
    event: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    data_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
