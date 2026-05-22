from __future__ import annotations

from typing import Any


class BodyAgent:
    name = "body_agent"
    node_name = "body_agent"

    async def run(self, runtime: Any, **kwargs: Any) -> Any:
        return await runtime._generate_body(
            kwargs["run"],
            kwargs["selected_title"],
            kwargs["outline_result"],
        )
