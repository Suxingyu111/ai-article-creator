from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class ArticleAgent(Protocol):
    name: str
    node_name: str

    async def run(self, runtime: Any, **kwargs: Any) -> Any:
        ...


@dataclass(frozen=True)
class AgentDescriptor:
    name: str
    node_name: str
    output_schema: str
