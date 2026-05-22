from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.ai.schemas import AssetPlacementResult


@dataclass(frozen=True)
class AssetGenerationResult:
    asset_results: list[dict[str, Any]]
    placements: list[AssetPlacementResult]


class AssetGenerationAgent:
    name = "asset_generation_agent"
    node_name = "asset_generation_agent"

    async def run(self, runtime: Any, **kwargs: Any) -> AssetGenerationResult:
        asset_results, placements = await runtime._generate_assets(
            kwargs["run"],
            kwargs["article"],
            kwargs["asset_plan"],
        )
        return AssetGenerationResult(asset_results=asset_results, placements=placements)
