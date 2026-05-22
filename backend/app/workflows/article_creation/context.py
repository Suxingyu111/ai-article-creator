from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models.articles import Article, ArticleRun


@dataclass
class ArticleCreationContext:
    session: AsyncSession
    settings: Settings
    run: ArticleRun
    article: Article
    events: Any
    agent_logger: Any
    ai: Any
    log_sessionmaker: async_sessionmaker[AsyncSession] | None = None
