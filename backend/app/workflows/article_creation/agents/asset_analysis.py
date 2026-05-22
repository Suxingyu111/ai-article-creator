from __future__ import annotations

from typing import Any


class AssetAnalysisAgent:
    name = "asset_analysis_agent"
    node_name = "asset_analysis_agent"

    async def run(self, runtime: Any, **kwargs: Any) -> Any:
        return await runtime._plan_assets(
            kwargs["run"],
            kwargs["selected_title"],
            kwargs["outline_result"],
            kwargs["body_result"],
            kwargs["semantic_blocks"],
        )
