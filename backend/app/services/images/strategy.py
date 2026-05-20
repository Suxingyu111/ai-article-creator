from __future__ import annotations

import os
import shutil
from pathlib import Path

from app.ai.schemas import VisualSlotPlan
from app.core.config import Settings
from app.services.images.base import ImageServiceContext, ProviderDecision
from app.services.images.registry import ImageServiceRegistry

_VISUAL_TYPE_DEFAULTS = {
    "real_photo": ["pexels", "nano_banana", "svg"],
    "generated_image": ["nano_banana", "pexels", "svg"],
    "diagram": ["mermaid", "svg"],
    "chart": ["mermaid", "svg"],
    "icon": ["iconify", "svg"],
    "concept_svg": ["svg", "mermaid", "nano_banana"],
    "humor_meme": ["bing_meme", "nano_banana"],
}

_COST_TIERS = {
    "pexels": "low",
    "mermaid": "low",
    "iconify": "low",
    "svg": "low",
    "bing_meme": "medium",
    "nano_banana": "high",
}


class ImageServiceStrategy:
    def __init__(self, *, settings: Settings, registry: ImageServiceRegistry) -> None:
        self.settings = settings
        self.registry = registry

    def decide(self, *, slot: VisualSlotPlan, context: ImageServiceContext) -> ProviderDecision:
        preferred = [_normalize_provider(provider) for provider in slot.provider_preference]
        default_chain = _VISUAL_TYPE_DEFAULTS.get(slot.visual_type, ["svg"])
        chain = _dedupe([*default_chain, *preferred])
        if slot.visual_type == "humor_meme" and "humor" not in slot.intent_tags:
            chain = [provider for provider in chain if provider != "bing_meme"]
        if slot.risk_level == "high":
            chain = [provider for provider in chain if provider != "bing_meme"]
        if "svg" not in chain and slot.visual_type != "humor_meme":
            chain.append("svg")

        skipped: list[dict] = []
        available_chain: list[str] = []
        for provider in chain:
            if not self.registry.has(provider):
                skipped.append({"provider": provider, "reason": "provider_not_registered"})
                continue
            availability = _availability_for_provider(
                provider=provider,
                settings=self.settings,
                context=context,
            )
            if availability is not None:
                skipped.append({"provider": provider, "reason": availability})
                continue
            available_chain.append(provider)

        if not available_chain:
            available_chain = ["svg"]
        if "svg" not in available_chain and slot.visual_type != "humor_meme":
            available_chain.append("svg")

        selected = available_chain[0]
        return ProviderDecision(
            slot_id=slot.slot_id,
            selected_provider=selected,
            fallback_chain=available_chain,
            reason=_reason_for_selection(slot=slot, provider=selected),
            skipped_providers=skipped,
            cost_tier=_COST_TIERS.get(selected, "low"),
            risk_level=slot.risk_level,
        )


def _availability_for_provider(
    *,
    provider: str,
    settings: Settings,
    context: ImageServiceContext,
) -> str | None:
    if settings.asset_provider_mock_mode:
        return None
    entitlement = {
        "pexels": "pexels_search",
        "nano_banana": "nano_banana",
        "mermaid": "mermaid",
        "iconify": "iconify",
        "bing_meme": "meme_search",
        "svg": None,
    }.get(provider)
    if entitlement and entitlement not in context.entitlements:
        return "entitlement_missing"
    if provider == "pexels" and not settings.pexels_api_key:
        return "PEXELS_API_KEY_missing"
    if provider == "pexels" and context.quota_snapshot.get("stock_search", 1) <= 0:
        return "stock_search_quota_exhausted"
    if provider == "nano_banana" and not settings.gemini_api_key:
        return "GEMINI_API_KEY_missing"
    if provider == "nano_banana" and "ai_image_generation" not in context.entitlements:
        return "ai_image_generation_entitlement_missing"
    if provider == "nano_banana" and context.quota_snapshot.get("ai_image_generation", 1) <= 0:
        return "ai_image_generation_quota_exhausted"
    if provider == "mermaid" and not _command_available(settings.mermaid_cli_path):
        return "MERMAID_CLI_unavailable"
    if provider == "bing_meme" and not settings.bing_search_api_key:
        return "BING_SEARCH_API_KEY_missing"
    if provider == "bing_meme" and context.quota_snapshot.get("meme_search", 1) <= 0:
        return "meme_search_quota_exhausted"
    return None


def _command_available(command: str) -> bool:
    if not command:
        return False
    if "/" in command:
        path = Path(command)
        return path.exists() and os.access(path, os.X_OK)
    return shutil.which(command) is not None


def _reason_for_selection(*, slot: VisualSlotPlan, provider: str) -> str:
    reason_map = {
        "pexels": "段落需要真实场景素材，优先使用 Pexels 图库。",
        "nano_banana": "段落需要原创视觉或创意插画，优先使用 Nano Banana 生图。",
        "mermaid": "段落包含流程、结构或步骤说明，优先使用 Mermaid 图表。",
        "iconify": "段落适合轻量图标增强，优先使用 Iconify。",
        "bing_meme": "段落有轻松幽默表达意图，优先使用表情包搜索。",
        "svg": "段落适合受控概念示意图或作为低风险 fallback。",
    }
    return reason_map.get(provider, f"根据 {slot.visual_type} 选择 {provider}。")


def _normalize_provider(provider: str) -> str:
    normalized = provider.strip().lower()
    if normalized == "giphy":
        return "bing_meme"
    return normalized


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result
