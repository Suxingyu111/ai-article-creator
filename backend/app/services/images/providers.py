from __future__ import annotations

import io
import mimetypes
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.schemas import AssetCandidate, SelectedAssetCandidate, VisualSlotPlan
from app.core.config import Settings
from app.services.images.base import (
    GeneratedAssetPayload,
    ImageServiceContext,
    ServiceAvailability,
)
from app.services.images.rendering import render_provider_svg
from app.services.images.safety import ensure_public_http_url, escape_svg_text, sanitize_svg

_SUPPORTED_DOWNLOAD_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


class BaseImageService:
    provider = "base"
    asset_type = "image"
    required_entitlement: str | None = None

    def __init__(
        self,
        *,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.http_client = http_client

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        if self.required_entitlement and self.required_entitlement not in context.entitlements:
            return ServiceAvailability(
                available=False,
                reason="entitlement_missing",
                required_entitlement=self.required_entitlement,
            )
        return ServiceAvailability(available=True)

    def _candidate(self, *, slot: VisualSlotPlan, provider: str | None = None) -> AssetCandidate:
        provider = provider or self.provider
        return AssetCandidate(
            candidate_id=f"{provider}_{slot.slot_id}",
            slot_id=slot.slot_id,
            provider=provider,
            asset_type=self.asset_type,
            source_title=slot.caption,
            source_alt=slot.alt_text,
            width=1200,
            height=675,
            content_type="image/svg+xml",
            provider_score=95,
            raw_metadata={
                "visual_intent": slot.visual_intent,
                "query": slot.search_queries[0],
                "candidate_count": 1,
                "mock_mode": self.settings.asset_provider_mock_mode,
            },
        )

    def _svg_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        label: str,
        variant: str,
        metadata: dict[str, Any] | None = None,
    ) -> GeneratedAssetPayload:
        content = render_provider_svg(
            provider=self.provider,
            slot=slot,
            label=label,
            variant=variant,
        )
        return GeneratedAssetPayload(
            provider=self.provider,
            asset_type=self.asset_type,
            content=content,
            content_type="image/svg+xml",
            extension=".svg",
            source_url=selected.candidate.source_url,
            author_name=selected.candidate.author_name,
            author_url=selected.candidate.author_url,
            metadata={
                **selected.candidate.raw_metadata,
                "slot_id": slot.slot_id,
                "section_id": slot.section_id,
                "target_block_id": slot.target_block_id,
                "paragraph_index": slot.paragraph_index,
                "anchor_hash": slot.anchor_hash,
                "placement_kind": slot.placement_kind,
                "insertion_rule": slot.insertion_rule,
                "visual_intent": slot.visual_intent,
                "search_queries": slot.search_queries,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "alt_text": slot.alt_text,
                "caption": slot.caption,
                "persistence_status": "payload_generated",
                **(metadata or {}),
            },
        )


class PexelsImageSearchService(BaseImageService):
    provider = "pexels"
    asset_type = "image"
    required_entitlement = "pexels_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.pexels_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="pexels_api_key_missing",
            required_config="PEXELS_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            return [self._candidate(slot=slot)]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            candidates: list[AssetCandidate] = []
            seen: set[str] = set()
            for query in _queries(slot):
                response = await client.get(
                    f"{self.settings.pexels_api_base_url.rstrip('/')}/v1/search",
                    headers={"Authorization": self.settings.pexels_api_key or ""},
                    params={
                        "query": query,
                        "orientation": _orientation_for_slot(slot),
                        "locale": _locale_for_query(query),
                        "page": 1,
                        "per_page": 12,
                    },
                )
                response.raise_for_status()
                for photo in response.json().get("photos") or []:
                    if not isinstance(photo, dict):
                        continue
                    src = photo.get("src")
                    if not isinstance(src, dict):
                        continue
                    image_url = _first_string(src, "large", "landscape", "large2x", "original")
                    source_url = _string_or_none(photo.get("url"))
                    if image_url is None or source_url is None or source_url in seen:
                        continue
                    seen.add(source_url)
                    candidates.append(
                        AssetCandidate(
                            candidate_id=f"pexels_{photo.get('id') or len(candidates) + 1}",
                            slot_id=slot.slot_id,
                            provider="pexels",
                            asset_type="image",
                            preview_url=image_url,
                            source_url=source_url,
                            source_title=_string_or_none(photo.get("alt")),
                            source_alt=_string_or_none(photo.get("alt")),
                            author_name=_string_or_none(photo.get("photographer")),
                            author_url=_string_or_none(photo.get("photographer_url")),
                            width=(
                                photo.get("width")
                                if isinstance(photo.get("width"), int)
                                else None
                            ),
                            height=(
                                photo.get("height")
                                if isinstance(photo.get("height"), int)
                                else None
                            ),
                            avg_color=_string_or_none(photo.get("avg_color")),
                            content_type="image/jpeg",
                            raw_metadata={
                                "pexels_photo_id": photo.get("id"),
                                "image_source_url": image_url,
                                "photographer": _string_or_none(photo.get("photographer")),
                                "photographer_url": _string_or_none(photo.get("photographer_url")),
                                "candidate_count": len(candidates) + 1,
                                "query": query,
                            },
                        )
                    )
            if not candidates:
                raise ValueError("pexels_no_candidates")
            return candidates

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        if self.settings.asset_provider_mock_mode:
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="Pexels 图库",
                variant="photo",
                metadata={"persistence_status": "mock_pexels_generated"},
            )
        image_url = _string_or_none(selected.candidate.raw_metadata.get("image_source_url"))
        image_url = image_url or selected.candidate.preview_url
        if image_url is None:
            raise ValueError("pexels_missing_image_url")
        ensure_public_http_url(image_url)
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(image_url)
            response.raise_for_status()
            content = response.content
        content_type = _ensure_downloaded_image_response(
            response=response,
            content=content,
            max_bytes=self.settings.max_asset_bytes,
        )
        extension = _extension_from_response(response, image_url)
        return GeneratedAssetPayload(
            provider="pexels",
            asset_type="image",
            content=content,
            content_type=content_type,
            extension=extension,
            source_url=selected.candidate.source_url,
            author_name=selected.candidate.author_name,
            author_url=selected.candidate.author_url,
            metadata={
                **selected.candidate.raw_metadata,
                "visual_intent": slot.visual_intent,
                "search_queries": slot.search_queries,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "payload_downloaded",
            },
        )


class NanoBananaImageService(BaseImageService):
    provider = "nano_banana"
    asset_type = "image"
    required_entitlement = "nano_banana"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if "ai_image_generation" not in context.entitlements:
            return ServiceAvailability(
                available=False,
                reason="ai_image_generation_entitlement_missing",
                required_entitlement="ai_image_generation",
            )
        if self.settings.asset_provider_mock_mode or self.settings.gemini_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="gemini_api_key_missing",
            required_config="GEMINI_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        return [self._candidate(slot=slot)]

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        if self.settings.asset_provider_mock_mode:
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="Nano Banana",
                variant="concept",
                metadata={
                    "model": self.settings.gemini_image_model,
                    "prompt": slot.generation_prompt,
                    "persistence_status": "mock_gemini_generated",
                },
            )
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ValueError("google_genai_not_installed") from exc
        client = genai.Client(api_key=self.settings.gemini_api_key)
        response = client.models.generate_content(
            model=self.settings.gemini_image_model,
            contents=slot.generation_prompt,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
                image_config=types.ImageConfig(aspect_ratio=slot.aspect_ratio),
            ),
        )
        for part in response.parts:
            image = part.as_image() if getattr(part, "inline_data", None) else None
            if image is None:
                continue
            with io.BytesIO() as buffer:
                image.save(buffer, format="PNG")
                content = buffer.getvalue()
            _ensure_size(content, self.settings.max_asset_bytes)
            return GeneratedAssetPayload(
                provider="nano_banana",
                asset_type="image",
                content=content,
                content_type="image/png",
                extension=".png",
                source_url=None,
                author_name=None,
                author_url=None,
                metadata={
                    "visual_intent": slot.visual_intent,
                    "prompt": slot.generation_prompt,
                    "negative_prompt": slot.negative_prompt,
                    "model": self.settings.gemini_image_model,
                    "selected_candidate_id": selected.candidate.candidate_id,
                    "match_score": selected.assessment.final_score,
                    "selected_reason": selected.assessment.selected_reason,
                    "persistence_status": "gemini_generated",
                },
            )
        raise ValueError("gemini_no_image_data")


class MermaidDiagramService(BaseImageService):
    provider = "mermaid"
    asset_type = "diagram"
    required_entitlement = "mermaid"

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        return [self._candidate(slot=slot)]

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        source = _mermaid_source_for_slot(slot)
        if self.settings.asset_provider_mock_mode:
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="Mermaid 流程图",
                variant="diagram",
                metadata={
                    "mermaid_source": source,
                    "diagram_type": "flowchart",
                    "persistence_status": "mock_mermaid_rendered",
                },
            )
        _validate_mermaid_source(source)
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "diagram.mmd"
            output_path = Path(temp_dir) / "diagram.svg"
            input_path.write_text(source, encoding="utf-8")
            subprocess.run(
                [
                    self.settings.mermaid_cli_path,
                    "-i",
                    str(input_path),
                    "-o",
                    str(output_path),
                    "-t",
                    "neutral",
                    "-b",
                    "transparent",
                    "-q",
                ],
                check=True,
                timeout=self.settings.mermaid_render_timeout_seconds,
                capture_output=True,
            )
            content = sanitize_svg(output_path.read_text(encoding="utf-8")).encode("utf-8")
        return GeneratedAssetPayload(
            provider="mermaid",
            asset_type="diagram",
            content=content,
            content_type="image/svg+xml",
            extension=".svg",
            source_url=None,
            author_name=None,
            author_url=None,
            metadata={
                "visual_intent": slot.visual_intent,
                "mermaid_source": source,
                "diagram_type": "flowchart",
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "mermaid_rendered",
            },
        )


class IconifyIconService(BaseImageService):
    provider = "iconify"
    asset_type = "icon"
    required_entitlement = "iconify"

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            candidate = self._candidate(slot=slot)
            return [
                candidate.model_copy(
                    update={
                        "source_url": "https://iconify.design/icon-sets/lucide/",
                        "license_title": "ISC",
                        "license_url": "https://github.com/lucide-icons/lucide/blob/main/LICENSE",
                        "raw_metadata": {
                            **candidate.raw_metadata,
                            "icon_id": "lucide:sparkles",
                            "icon_prefix": "lucide",
                            "icon_name": "sparkles",
                            "license_title": "ISC",
                        },
                    }
                )
            ]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(
                f"{self.settings.iconify_api_base_url.rstrip('/')}/search",
                params={"query": slot.search_queries[0], "limit": 32},
            )
            response.raise_for_status()
            payload = response.json()
        icons = payload.get("icons") if isinstance(payload, dict) else None
        if not isinstance(icons, list) or not icons:
            raise ValueError("iconify_no_candidates")
        collections = payload.get("collections") if isinstance(payload, dict) else {}
        candidates: list[AssetCandidate] = []
        for icon_id in icons[:16]:
            if not isinstance(icon_id, str) or ":" not in icon_id:
                continue
            prefix, name = icon_id.split(":", 1)
            collection = collections.get(prefix, {}) if isinstance(collections, dict) else {}
            license_info = collection.get("license", {}) if isinstance(collection, dict) else {}
            candidates.append(
                AssetCandidate(
                    candidate_id=f"iconify_{prefix}_{name}",
                    slot_id=slot.slot_id,
                    provider="iconify",
                    asset_type="icon",
                    source_url=f"https://icon-sets.iconify.design/{prefix}/{name}/",
                    source_title=icon_id,
                    source_alt=slot.alt_text,
                    width=1200,
                    height=675,
                    content_type="image/svg+xml",
                    license_title=_string_or_none(license_info.get("title")),
                    license_url=_string_or_none(license_info.get("url")),
                    raw_metadata={
                        "icon_id": icon_id,
                        "icon_prefix": prefix,
                        "icon_name": name,
                        "collection_name": (
                            collection.get("name") if isinstance(collection, dict) else None
                        ),
                        "license_title": _string_or_none(license_info.get("title")),
                        "license_spdx": _string_or_none(license_info.get("spdx")),
                        "query": slot.search_queries[0],
                        "candidate_count": len(icons),
                    },
                )
            )
        if not candidates:
            raise ValueError("iconify_no_valid_candidates")
        return candidates

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        icon_prefix = selected.candidate.raw_metadata.get("icon_prefix")
        icon_name = selected.candidate.raw_metadata.get("icon_name")
        metadata = {
            "icon_id": selected.candidate.raw_metadata.get("icon_id"),
            "icon_prefix": icon_prefix,
            "icon_name": icon_name,
            "license_title": selected.candidate.license_title,
            "license_url": selected.candidate.license_url,
            "persistence_status": "icon_card_generated",
        }
        can_download_icon = (
            not self.settings.asset_provider_mock_mode
            and isinstance(icon_prefix, str)
            and isinstance(icon_name, str)
        )
        if can_download_icon:
            async with _client_or_existing(
                self.http_client,
                timeout=self.settings.asset_download_timeout_seconds,
            ) as client:
                response = await client.get(
                    f"{self.settings.iconify_api_base_url.rstrip('/')}/{icon_prefix}/{icon_name}.svg",
                    params={"height": "256"},
                )
                response.raise_for_status()
                icon_svg = sanitize_svg(response.text)
                content = _render_icon_card_svg(
                    slot=slot,
                    selected=selected,
                    icon_svg=icon_svg,
                )
            _ensure_size(content, self.settings.max_asset_bytes)
            return GeneratedAssetPayload(
                provider="iconify",
                asset_type="icon",
                content=content,
                content_type="image/svg+xml",
                extension=".svg",
                source_url=selected.candidate.source_url,
                author_name=selected.candidate.author_name,
                author_url=selected.candidate.author_url,
                metadata={
                    **metadata,
                    "visual_intent": slot.visual_intent,
                    "paragraph_excerpt": slot.paragraph_excerpt,
                    "search_queries": slot.search_queries,
                    "card_template": "semantic_icon_card",
                    "selected_candidate_id": selected.candidate.candidate_id,
                    "match_score": selected.assessment.final_score,
                    "selected_reason": selected.assessment.selected_reason,
                    "persistence_status": "icon_card_rendered",
                },
            )
        return self._svg_payload(
            slot=slot,
            selected=selected,
            label="Iconify 图标",
            variant="icon",
            metadata=metadata,
        )


class BingMemeImageService(BaseImageService):
    provider = "bing_meme"
    asset_type = "image"
    required_entitlement = "meme_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.bing_search_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="bing_search_api_key_missing",
            required_config="BING_SEARCH_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            candidate = self._candidate(slot=slot)
            return [
                candidate.model_copy(
                    update={
                        "source_url": "https://www.bing.com/images/search",
                        "raw_metadata": {
                            **candidate.raw_metadata,
                            "safe_search": "Strict",
                            "meme_query": f"{slot.search_queries[0]} meme",
                        },
                    }
                )
            ]
        query = f"{slot.search_queries[0]} meme reaction image"
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(
                self.settings.bing_image_search_endpoint,
                headers={"Ocp-Apim-Subscription-Key": self.settings.bing_search_api_key or ""},
                params={
                    "q": query,
                    "count": 20,
                    "safeSearch": "Strict",
                    "imageType": "Photo",
                    "mkt": "zh-CN",
                },
            )
            response.raise_for_status()
            payload = response.json()
        items = payload.get("value") if isinstance(payload, dict) else None
        if not isinstance(items, list) or not items:
            raise ValueError("bing_meme_no_candidates")
        candidates = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            content_url = _string_or_none(item.get("contentUrl"))
            host_url = _string_or_none(item.get("hostPageUrl"))
            if not content_url:
                continue
            candidates.append(
                AssetCandidate(
                    candidate_id=f"bing_meme_{index + 1}",
                    slot_id=slot.slot_id,
                    provider="bing_meme",
                    asset_type="image",
                    preview_url=content_url,
                    source_url=host_url,
                    source_title=_string_or_none(item.get("name")),
                    source_alt=_string_or_none(item.get("name")),
                    width=item.get("width") if isinstance(item.get("width"), int) else None,
                    height=item.get("height") if isinstance(item.get("height"), int) else None,
                    content_type=_string_or_none(item.get("encodingFormat")),
                    raw_metadata={
                        "safe_search": "Strict",
                        "meme_query": query,
                        "host_page_display_url": _string_or_none(item.get("hostPageDisplayUrl")),
                        "image_source_url": content_url,
                        "query": query,
                        "candidate_count": len(items),
                    },
                )
            )
        if not candidates:
            raise ValueError("bing_meme_no_valid_candidates")
        return candidates

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        if self.settings.asset_provider_mock_mode:
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="表情包搜索",
                variant="meme",
                metadata={"safe_search": "Strict", "persistence_status": "mock_meme_generated"},
            )
        image_url = _string_or_none(selected.candidate.raw_metadata.get("image_source_url"))
        image_url = image_url or selected.candidate.preview_url
        if image_url is None:
            raise ValueError("bing_meme_missing_image_url")
        ensure_public_http_url(image_url)
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(image_url)
            response.raise_for_status()
            content = response.content
        content_type = _ensure_downloaded_image_response(
            response=response,
            content=content,
            max_bytes=self.settings.max_asset_bytes,
        )
        extension = _extension_from_response(response, image_url)
        return GeneratedAssetPayload(
            provider="bing_meme",
            asset_type="image",
            content=content,
            content_type=content_type,
            extension=extension,
            source_url=selected.candidate.source_url,
            author_name=None,
            author_url=None,
            metadata={
                **selected.candidate.raw_metadata,
                "visual_intent": slot.visual_intent,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "meme_downloaded",
            },
        )


class SvgConceptDiagramService(BaseImageService):
    provider = "svg"
    asset_type = "svg"
    required_entitlement = None

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        return [self._candidate(slot=slot)]

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        return self._svg_payload(
            slot=slot,
            selected=selected,
            label="SVG 示意图",
            variant="concept",
            metadata={
                "diagram_kind": slot.provider_constraints.get("diagram_kind", "concept"),
                "persistence_status": "concept_svg_generated",
            },
        )


class _client_or_existing:
    def __init__(self, client: httpx.AsyncClient | None, *, timeout: int) -> None:
        self.client = client
        self.timeout = timeout
        self.created: httpx.AsyncClient | None = None

    async def __aenter__(self) -> httpx.AsyncClient:
        if self.client is not None:
            return self.client
        self.created = httpx.AsyncClient(timeout=self.timeout, follow_redirects=True)
        return self.created

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self.created is not None:
            await self.created.aclose()


def _mermaid_source_for_slot(slot: VisualSlotPlan) -> str:
    labels = _short_labels(slot)
    return (
        "flowchart TD\n"
        f"    A[{labels[0]}] --> B[{labels[1]}]\n"
        f"    B --> C[{labels[2]}]\n"
    )


def _short_labels(slot: VisualSlotPlan) -> list[str]:
    raw = [
        slot.provider_constraints.get("step_1"),
        slot.provider_constraints.get("step_2"),
        slot.provider_constraints.get("step_3"),
    ]
    fallback = ["输入", "处理", "输出"]
    labels = []
    for index, value in enumerate(raw):
        text = str(value or fallback[index]).replace("[", "").replace("]", "")
        labels.append(text[:18])
    return labels


def _validate_mermaid_source(source: str) -> None:
    if len(source) > 8000:
        raise ValueError("mermaid_source_too_large")
    lowered = source.lower()
    blocked = ("<script", "<foreignobject", "javascript:", "click ", "href")
    if any(pattern in lowered for pattern in blocked):
        raise ValueError("mermaid_source_unsafe")


def _render_icon_card_svg(
    *,
    slot: VisualSlotPlan,
    selected: SelectedAssetCandidate,
    icon_svg: str,
) -> bytes:
    title = escape_svg_text(slot.caption, limit=80)
    intent = escape_svg_text(slot.visual_intent, limit=120)
    excerpt = escape_svg_text(slot.paragraph_excerpt, limit=120)
    icon_id = escape_svg_text(str(selected.candidate.raw_metadata.get("icon_id") or ""), limit=80)
    icon_inner = _svg_inner(icon_svg)
    svg = "\n".join(
        [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" '
            f'viewBox="0 0 1200 675" role="img" aria-label="{title}">',
            '  <rect width="1200" height="675" fill="#f8fafc"/>',
            '  <rect x="64" y="58" width="1072" height="559" rx="28" '
            'fill="#ffffff" stroke="#6d28d9" stroke-width="4"/>',
            '  <rect x="104" y="98" width="244" height="54" rx="27" fill="#6d28d9"/>',
            '  <text x="132" y="134" fill="#ffffff" font-family="Arial, sans-serif" '
            'font-size="26" font-weight="700">Iconify 图标卡片</text>',
            '  <circle cx="250" cy="362" r="116" fill="#ede9fe"/>',
            '  <g transform="translate(134 246) scale(9.66)" fill="none" '
            'stroke="#6d28d9" stroke-width="1.8" stroke-linecap="round" '
            'stroke-linejoin="round">',
            f"    {icon_inner}",
            "  </g>",
            '  <text x="430" y="284" fill="#111827" font-family="Arial, sans-serif" '
            f'font-size="46" font-weight="700">{title}</text>',
            '  <text x="430" y="356" fill="#334155" font-family="Arial, sans-serif" '
            f'font-size="28">{intent}</text>',
            '  <text x="430" y="424" fill="#64748b" font-family="Arial, sans-serif" '
            f'font-size="22">{excerpt}</text>',
            '  <text x="430" y="504" fill="#7c3aed" font-family="Arial, sans-serif" '
            f'font-size="20">{icon_id}</text>',
            "</svg>",
        ]
    )
    return sanitize_svg(svg).encode("utf-8")


def _svg_inner(svg: str) -> str:
    match = re.search(r"<svg\b[^>]*>(?P<body>.*)</svg>\s*$", svg, re.IGNORECASE | re.DOTALL)
    if match is None:
        return svg
    return match.group("body").strip()


def _queries(slot: VisualSlotPlan) -> list[str]:
    values: list[str] = []
    for value in slot.search_queries + slot.must_include:
        normalized = " ".join(value.split()).strip()
        if normalized and normalized.lower() not in {item.lower() for item in values}:
            values.append(normalized)
    return values[:5] or [slot.visual_intent]


def _orientation_for_slot(slot: VisualSlotPlan) -> str:
    if slot.aspect_ratio in {"1:1", "square"}:
        return "square"
    if slot.aspect_ratio in {"3:4", "4:5", "portrait", "9:16"}:
        return "portrait"
    return "landscape"


def _locale_for_query(query: str) -> str:
    ascii_chars = sum(1 for char in query if char.isascii() and char.isalpha())
    non_ascii_chars = sum(1 for char in query if not char.isascii())
    return "en-US" if ascii_chars >= non_ascii_chars else "zh-CN"


def _first_string(values: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = values.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _string_or_none(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _extension_from_response(response: httpx.Response, image_url: str) -> str:
    content_type = response.headers.get("content-type", "").split(";")[0].strip()
    extension = mimetypes.guess_extension(content_type) if content_type else None
    if extension == ".jpe":
        return ".jpg"
    if extension in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}:
        return ".jpg" if extension == ".jpeg" else extension
    suffix = Path(urlparse(image_url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}:
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def _ensure_downloaded_image_response(
    *,
    response: httpx.Response,
    content: bytes,
    max_bytes: int,
) -> str:
    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in _SUPPORTED_DOWNLOAD_IMAGE_TYPES:
        raise ValueError("asset_content_type_unsupported")
    _ensure_size(content, max_bytes)
    return content_type


def _ensure_size(content: bytes, max_bytes: int) -> None:
    if len(content) > max_bytes:
        raise ValueError("asset_too_large")
