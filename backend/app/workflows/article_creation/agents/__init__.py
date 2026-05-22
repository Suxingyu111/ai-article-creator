from __future__ import annotations

from collections.abc import Iterable

from app.workflows.article_creation.agents.asset_analysis import AssetAnalysisAgent
from app.workflows.article_creation.agents.asset_generation import AssetGenerationAgent
from app.workflows.article_creation.agents.base import ArticleAgent
from app.workflows.article_creation.agents.body import BodyAgent
from app.workflows.article_creation.agents.outline import OutlineAgent
from app.workflows.article_creation.agents.title import TitleAgent


class ArticleAgentRegistry:
    def __init__(self, agents: Iterable[ArticleAgent]) -> None:
        self._agents = {agent.name: agent for agent in agents}
        self._order = [agent.name for agent in agents]

    def get(self, name: str) -> ArticleAgent:
        return self._agents[name]

    def names(self) -> list[str]:
        return list(self._order)


def build_default_agent_registry() -> ArticleAgentRegistry:
    return ArticleAgentRegistry(
        [
            TitleAgent(),
            OutlineAgent(),
            BodyAgent(),
            AssetAnalysisAgent(),
            AssetGenerationAgent(),
        ]
    )


__all__ = [
    "ArticleAgent",
    "ArticleAgentRegistry",
    "AssetAnalysisAgent",
    "AssetGenerationAgent",
    "BodyAgent",
    "OutlineAgent",
    "TitleAgent",
    "build_default_agent_registry",
]
