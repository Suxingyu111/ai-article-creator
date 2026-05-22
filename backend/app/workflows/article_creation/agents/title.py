from __future__ import annotations

from typing import Any


class TitleAgent:
    name = "title_agent"
    node_name = "title_agent"

    async def run(self, runtime: Any, **kwargs: Any) -> Any:
        return await runtime._generate_title(kwargs["run"])
