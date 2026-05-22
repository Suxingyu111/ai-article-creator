from __future__ import annotations

from typing import Any


class OutlineAgent:
    name = "outline_agent"
    node_name = "outline_agent"

    async def run(self, runtime: Any, **kwargs: Any) -> Any:
        return await runtime._generate_outline(kwargs["run"], kwargs["selected_title"])
