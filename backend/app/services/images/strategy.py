from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from app.ai.schemas import VisualSlotPlan
from app.core.config import Settings
from app.services.images.base import ImageServiceContext, ProviderDecision
from app.services.images.registry import ImageServiceRegistry

_VISUAL_TYPE_DEFAULTS = {
    "real_photo": ["pexels", "unsplash", "pixabay", "openverse", "openai_image", "svg"],
    "generated_image": ["nano_banana", "openai_image", "svg"],
    "diagram": ["mermaid", "svg", "openai_image"],
    "chart": ["mermaid", "svg"],
    "icon": ["iconify", "noun_project", "svg"],
    "concept_svg": ["svg", "mermaid", "openai_image"],
    "humor_meme": ["local_meme_template", "imgflip", "giphy", "bing_meme", "openai_image"],
}
_MEME_PROVIDERS = {"bing_meme", "giphy", "imgflip", "local_meme_template"}
_MEME_INTENT_TAGS = {"humor", "meme", "emoji", "reaction", "social"}

_COST_TIERS = {
    "pexels": "low",
    "unsplash": "low",
    "pixabay": "low",
    "openverse": "low",
    "mermaid": "low",
    "iconify": "low",
    "svg": "low",
    "bing_meme": "medium",
    "local_meme_template": "low",
    "imgflip": "medium",
    "giphy": "medium",
    "nano_banana": "high",
    "openai_image": "high",
}


class ImageServiceStrategy:
    def __init__(self, *, settings: Settings, registry: ImageServiceRegistry) -> None:
        self.settings = settings
        self.registry = registry

    def decide(self, *, slot: VisualSlotPlan, context: ImageServiceContext) -> ProviderDecision:
        preferred = [_normalize_provider(provider) for provider in slot.provider_preference]
        default_chain = _chain_for_slot(slot=slot, context=context, settings=self.settings)
        if _has_configured_fallback_policy(slot=slot, settings=self.settings):
            chain = _dedupe(default_chain)
        else:
            chain = _dedupe([*preferred, *default_chain])
        skipped: list[dict] = []
        svg_allowed = _svg_allowed_for_slot(slot)
        has_meme_intent = _has_meme_intent(slot=slot)
        if not has_meme_intent:
            removed_meme_providers = [
                provider
                for provider in chain
                if provider in _MEME_PROVIDERS
            ]
            chain = [
                provider
                for provider in chain
                if provider not in _MEME_PROVIDERS
            ]
            skipped.extend(
                {"provider": provider, "reason": "meme_intent_missing"}
                for provider in removed_meme_providers
            )
            if slot.visual_type == "humor_meme":
                chain = _dedupe(["svg", *chain])
        if slot.risk_level == "high":
            removed_meme_providers = [
                provider
                for provider in chain
                if provider in _MEME_PROVIDERS
            ]
            chain = [
                provider
                for provider in chain
                if provider not in _MEME_PROVIDERS
            ]
            skipped.extend(
                {"provider": provider, "reason": "high_risk_meme_blocked"}
                for provider in removed_meme_providers
            )
        if not svg_allowed:
            removed_svg = [provider for provider in chain if provider == "svg"]
            chain = [provider for provider in chain if provider != "svg"]
            skipped.extend(
                {"provider": provider, "reason": "svg_not_allowed_for_slot"}
                for provider in removed_svg
            )
        if svg_allowed and "svg" not in chain and slot.visual_type != "humor_meme":
            chain.append("svg")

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
            return ProviderDecision(
                slot_id=slot.slot_id,
                selected_provider="skip_slot",
                fallback_chain=[],
                reason=_skip_reason_for_slot(slot),
                skipped_providers=skipped,
                cost_tier="none",
                risk_level=slot.risk_level,
            )
        if svg_allowed and "svg" not in available_chain and slot.visual_type != "humor_meme":
            available_chain.append("svg")

        selected = available_chain[0]
        return ProviderDecision(
            slot_id=slot.slot_id,
            selected_provider=selected,
            fallback_chain=available_chain,
            reason=_reason_for_selection(slot=slot, provider=selected),
            skipped_providers=skipped,
            cost_tier=_cost_tier_for_provider(provider=selected, settings=self.settings),
            risk_level=slot.risk_level,
        )


def _availability_for_provider(
    *,
    provider: str,
    settings: Settings,
    context: ImageServiceContext,
) -> str | None:
    provider_policy = _provider_policy(settings).get(provider, {})
    if provider_policy.get("enabled") is False:
        return "provider_disabled"
    if settings.asset_provider_mock_mode:
        return None
    required_configs = provider_policy.get("required_configs")
    if isinstance(required_configs, list):
        for config_name in required_configs:
            if not _settings_value_for_env(settings=settings, env_name=str(config_name)):
                return f"{config_name}_missing"
    entitlement = {
        "pexels": "pexels_search",
        "unsplash": "stock_search",
        "pixabay": "stock_search",
        "openverse": "stock_search",
        "nano_banana": "nano_banana",
        "openai_image": "ai_image_generation",
        "mermaid": "mermaid",
        "iconify": "iconify",
        "bing_meme": "meme_search",
        "local_meme_template": "meme_search",
        "imgflip": "meme_search",
        "giphy": "meme_search",
        "svg": None,
    }.get(provider)
    if entitlement and entitlement not in context.entitlements:
        return "entitlement_missing"
    if provider == "pexels" and not settings.pexels_api_key:
        return "PEXELS_API_KEY_missing"
    if provider == "pexels" and _quota_exhausted(context, "stock_search"):
        return "stock_search_quota_exhausted"
    if provider == "unsplash" and not settings.unsplash_access_key:
        return "UNSPLASH_ACCESS_KEY_missing"
    if provider in {"unsplash", "pixabay", "openverse"} and _quota_exhausted(
        context,
        "stock_search",
    ):
        return "stock_search_quota_exhausted"
    if provider == "pixabay" and not settings.pixabay_api_key:
        return "PIXABAY_API_KEY_missing"
    if provider == "nano_banana" and not settings.gemini_api_key:
        return "GEMINI_API_KEY_missing"
    if provider == "nano_banana" and "ai_image_generation" not in context.entitlements:
        return "ai_image_generation_entitlement_missing"
    if provider == "nano_banana" and _quota_exhausted(context, "ai_image_generation"):
        return "ai_image_generation_quota_exhausted"
    if provider == "openai_image" and not settings.openai_api_key:
        return "OPENAI_API_KEY_missing"
    if provider == "openai_image" and _quota_exhausted(context, "ai_image_generation"):
        return "ai_image_generation_quota_exhausted"
    if provider == "mermaid" and not _command_available(settings.mermaid_cli_path):
        return "MERMAID_CLI_unavailable"
    if provider == "bing_meme" and not settings.bing_search_api_key:
        return "BING_SEARCH_API_KEY_missing"
    if provider == "giphy" and not settings.giphy_api_key:
        return "GIPHY_API_KEY_missing"
    if provider == "imgflip" and (not settings.imgflip_username or not settings.imgflip_password):
        return "IMGFLIP_CREDENTIALS_missing"
    meme_providers = {"bing_meme", "giphy", "imgflip", "local_meme_template"}
    if provider in meme_providers and _quota_exhausted(context, "meme_search"):
        return "meme_search_quota_exhausted"
    return None


def _quota_exhausted(context: ImageServiceContext, quota_type: str) -> bool:
    if context.unlimited_usage:
        return False
    return context.quota_snapshot.get(quota_type, 1) <= 0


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
        "unsplash": "段落需要高质量真实照片，优先使用 Unsplash 图库。",
        "pixabay": "段落需要通用照片、插画或矢量素材，优先使用 Pixabay。",
        "openverse": "段落适合开放授权素材，优先使用 Openverse。",
        "nano_banana": "段落需要原创视觉或创意插画，优先使用 Nano Banana 生图。",
        "openai_image": "段落需要原创视觉或图库兜底，优先使用 OpenAI Images。",
        "mermaid": "段落包含流程、结构或步骤说明，优先使用 Mermaid 图表。",
        "iconify": "段落适合轻量图标增强，优先使用 Iconify。",
        "local_meme_template": "段落有轻松幽默表达意图，优先使用本地精选表情包模板。",
        "imgflip": "段落有经典 meme 表达意图，优先使用 Imgflip 模板。",
        "giphy": "段落有社交化情绪表达意图，优先使用 GIPHY。",
        "bing_meme": "段落有轻松幽默表达意图，优先使用表情包搜索。",
        "svg": "段落适合受控概念示意图或作为低风险 fallback。",
    }
    return reason_map.get(provider, f"根据 {slot.visual_type} 选择 {provider}。")


def _normalize_provider(provider: str) -> str:
    normalized = provider.strip().lower()
    if normalized == "giphy":
        return "giphy"
    return normalized


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


def _has_meme_intent(*, slot: VisualSlotPlan) -> bool:
    tag_set = {tag.strip().lower() for tag in slot.intent_tags}
    if tag_set & _MEME_INTENT_TAGS:
        return True
    text = " ".join(
        [
            slot.paragraph_excerpt,
            slot.visual_intent,
            slot.generation_prompt,
            slot.alt_text,
            slot.caption,
            " ".join(slot.search_queries),
        ]
    )
    return _text_has_meme_intent(text)


def _text_has_meme_intent(text: str) -> bool:
    normalized = text.strip().lower()
    if not normalized:
        return False
    keywords = (
        "表情包",
        "meme",
        "reaction",
        "emoji",
        "动图",
        "搞笑",
        "幽默",
        "调侃",
        "吐槽",
        "玩笑",
        "梗图",
        "梗",
        "无奈表情",
        "尴尬表情",
        "崩溃表情",
        "社交传播",
        "轻松表达",
    )
    return any(keyword in normalized for keyword in keywords)


def _chain_for_slot(
    *,
    slot: VisualSlotPlan,
    context: ImageServiceContext,
    settings: Settings,
) -> list[str]:
    configured = _configured_fallback_policy(settings).get(slot.visual_type)
    if configured:
        if slot.risk_level == "high":
            chain = configured.get("high_risk_chain")
            if isinstance(chain, list) and chain:
                return [_normalize_provider(str(provider)) for provider in chain]
        if context.user_plan in {"vip", "premium", "pro"}:
            chain = configured.get("premium_user_chain")
            if isinstance(chain, list) and chain:
                return [_normalize_provider(str(provider)) for provider in chain]
        if context.user_plan == "free":
            chain = configured.get("free_user_chain")
            if isinstance(chain, list) and chain:
                return [_normalize_provider(str(provider)) for provider in chain]
        chain = configured.get("chain")
        if isinstance(chain, list) and chain:
            return [_normalize_provider(str(provider)) for provider in chain]
    return _VISUAL_TYPE_DEFAULTS.get(slot.visual_type, ["svg"])


def _configured_fallback_policy(settings: Settings) -> dict[str, dict]:
    raw = settings.image_fallback_policy_config
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {
        str(key): value
        for key, value in parsed.items()
        if isinstance(value, dict)
    }


def _has_configured_fallback_policy(*, slot: VisualSlotPlan, settings: Settings) -> bool:
    return slot.visual_type in _configured_fallback_policy(settings)


def _provider_policy(settings: Settings) -> dict[str, dict]:
    raw = settings.image_provider_policy_config
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if isinstance(parsed, dict) and isinstance(parsed.get("providers"), dict):
        parsed = parsed["providers"]
    if not isinstance(parsed, dict):
        return {}
    return {str(key): value for key, value in parsed.items() if isinstance(value, dict)}


def _settings_value_for_env(*, settings: Settings, env_name: str) -> object:
    field_name = env_name.lower()
    aliases = {
        "unsplash_access_key": "unsplash_access_key",
        "pixabay_api_key": "pixabay_api_key",
        "openai_api_key": "openai_api_key",
        "giphy_api_key": "giphy_api_key",
        "imgflip_username": "imgflip_username",
        "imgflip_password": "imgflip_password",
    }
    return getattr(settings, aliases.get(field_name, field_name), None)


def _cost_tier_for_provider(*, provider: str, settings: Settings) -> str:
    configured = _provider_policy(settings).get(provider, {}).get("cost_tier")
    if isinstance(configured, str) and configured:
        return configured
    return _COST_TIERS.get(provider, "low")


def _svg_allowed_for_slot(slot: VisualSlotPlan) -> bool:
    explicit = slot.svg_allowed
    if explicit is None and "svg_allowed" in slot.provider_constraints:
        explicit = bool(slot.provider_constraints.get("svg_allowed"))
    if explicit is not None:
        return bool(explicit)

    image_role = str(slot.image_role or slot.provider_constraints.get("image_role") or "")
    concreteness = str(
        slot.concreteness_level
        or slot.provider_constraints.get("concreteness_level")
        or ""
    )
    if image_role in {"entity_photo", "real_scene", "hero_cover"}:
        return False
    if concreteness in {"specific_entity", "specific_scene"}:
        return False
    if slot.visual_type in {"diagram", "chart", "concept_svg", "icon"}:
        return True
    return slot.visual_type not in {"real_photo", "generated_image"}


def _skip_reason_for_slot(slot: VisualSlotPlan) -> str:
    if not _svg_allowed_for_slot(slot):
        return "未找到可用真实图片来源，且当前段落不允许使用 SVG 兜底，跳过该配图槽以避免错图。"
    return "没有可用图片 provider，跳过该配图槽。"
