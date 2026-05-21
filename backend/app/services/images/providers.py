from __future__ import annotations

import base64
import io
import json
import mimetypes
import re
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree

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

_SUPPORTED_DOWNLOAD_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_GIPHY_SEARCH_QUERY_MAX_CHARS = 40
_MEME_SEARCH_QUERY_MAX_CHARS = 80
_SVG_EMOJI_PATTERN = re.compile(r"[\U0001f300-\U0001faff\u2600-\u27bf]\ufe0f?")


class BaseImageService:
    provider = "base"
    asset_type = "image"
    required_entitlement: str | None = None

    def __init__(
        self,
        *,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
        ai_client: Any | None = None,
    ) -> None:
        self.settings = settings
        self.http_client = http_client
        self.ai_client = ai_client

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


class UnsplashImageSearchService(BaseImageService):
    provider = "unsplash"
    asset_type = "image"
    required_entitlement = "stock_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.unsplash_access_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="unsplash_access_key_missing",
            required_config="UNSPLASH_ACCESS_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            return [
                self._candidate(slot=slot).model_copy(
                    update={
                        "source_url": "https://unsplash.com/photos/mock",
                        "license_title": "Unsplash API Terms",
                        "attribution_required": True,
                        "attribution_text": "Photo by Unsplash Mock on Unsplash",
                        "raw_metadata": {
                            **self._candidate(slot=slot).raw_metadata,
                            "license_policy": "unsplash_api_terms",
                            "image_source_url": "mock://unsplash",
                        },
                    }
                )
            ]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            candidates: list[AssetCandidate] = []
            seen: set[str] = set()
            for query in _queries(slot):
                response = await client.get(
                    f"{self.settings.unsplash_api_base_url.rstrip('/')}/search/photos",
                    headers={
                        "Authorization": f"Client-ID {self.settings.unsplash_access_key or ''}",
                        "Accept-Version": "v1",
                    },
                    params={
                        "query": query,
                        "orientation": _orientation_for_slot(slot),
                        "per_page": 12,
                        "content_filter": self.settings.unsplash_content_filter,
                    },
                )
                response.raise_for_status()
                for photo in response.json().get("results") or []:
                    if not isinstance(photo, dict):
                        continue
                    urls = photo.get("urls")
                    links = photo.get("links")
                    user = photo.get("user")
                    if not isinstance(urls, dict) or not isinstance(links, dict):
                        continue
                    image_url = _first_string(urls, "regular", "full", "raw")
                    source_url = _string_or_none(links.get("html"))
                    if image_url is None or source_url is None or source_url in seen:
                        continue
                    seen.add(source_url)
                    author_name, author_url = _author_from_unsplash_user(user)
                    candidates.append(
                        AssetCandidate(
                            candidate_id=f"unsplash_{photo.get('id') or len(candidates) + 1}",
                            slot_id=slot.slot_id,
                            provider="unsplash",
                            asset_type="image",
                            preview_url=image_url,
                            source_url=source_url,
                            source_title=_string_or_none(photo.get("description"))
                            or _string_or_none(photo.get("alt_description")),
                            source_alt=_string_or_none(photo.get("alt_description"))
                            or _string_or_none(photo.get("description")),
                            author_name=author_name,
                            author_url=author_url,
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
                            avg_color=_string_or_none(photo.get("color")),
                            content_type="image/jpeg",
                            license_title="Unsplash API Terms",
                            attribution_required=True,
                            attribution_text=(
                                f"Photo by {author_name} on Unsplash"
                                if author_name
                                else "Photo from Unsplash"
                            ),
                            raw_metadata={
                                "unsplash_photo_id": photo.get("id"),
                                "download_location": _string_or_none(
                                    links.get("download_location")
                                ),
                                "image_source_url": image_url,
                                "blur_hash": _string_or_none(photo.get("blur_hash")),
                                "license_policy": "unsplash_api_terms",
                                "query": query,
                                "candidate_count": len(candidates) + 1,
                            },
                        )
                    )
            if not candidates:
                raise ValueError("unsplash_no_candidates")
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
                label="Unsplash 图库",
                variant="photo",
                metadata=_attribution_metadata(
                    provider="unsplash",
                    source_url=selected.candidate.source_url,
                    author_name=selected.candidate.author_name,
                    author_url=selected.candidate.author_url,
                    license_title="Unsplash API Terms",
                    license_policy="unsplash_api_terms",
                    attribution_required=True,
                    extra={"persistence_status": "mock_unsplash_generated"},
                ),
            )
        image_url = _string_or_none(selected.candidate.raw_metadata.get("image_source_url"))
        if image_url is None:
            raise ValueError("unsplash_missing_image_url")
        ensure_public_http_url(image_url)
        tracked = False
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            download_location = _string_or_none(
                selected.candidate.raw_metadata.get("download_location")
            )
            if download_location and self.settings.unsplash_download_tracking_enabled:
                ensure_public_http_url(download_location)
                response = await client.get(
                    download_location,
                    headers={
                        "Authorization": f"Client-ID {self.settings.unsplash_access_key or ''}",
                        "Accept-Version": "v1",
                    },
                )
                response.raise_for_status()
                tracked = True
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
            provider="unsplash",
            asset_type="image",
            content=content,
            content_type=content_type,
            extension=extension,
            source_url=selected.candidate.source_url,
            author_name=selected.candidate.author_name,
            author_url=selected.candidate.author_url,
            metadata={
                **selected.candidate.raw_metadata,
                **_attribution_metadata(
                    provider="unsplash",
                    source_url=selected.candidate.source_url,
                    author_name=selected.candidate.author_name,
                    author_url=selected.candidate.author_url,
                    license_title="Unsplash API Terms",
                    license_policy="unsplash_api_terms",
                    attribution_required=True,
                ),
                "image_source_url": image_url,
                "unsplash_download_tracked": tracked,
                "visual_intent": slot.visual_intent,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "unsplash_downloaded",
            },
        )


class PixabayImageSearchService(BaseImageService):
    provider = "pixabay"
    asset_type = "image"
    required_entitlement = "stock_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.pixabay_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="pixabay_api_key_missing",
            required_config="PIXABAY_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            return [self._stock_mock_candidate(slot=slot, license_title="Pixabay Content License")]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            candidates: list[AssetCandidate] = []
            for query in _queries(slot):
                response = await client.get(
                    self.settings.pixabay_api_base_url,
                    params={
                        "key": self.settings.pixabay_api_key or "",
                        "q": query,
                        "image_type": _pixabay_image_type(slot),
                        "orientation": _orientation_for_slot(slot),
                        "safesearch": str(self.settings.pixabay_safesearch).lower(),
                        "per_page": 12,
                    },
                )
                response.raise_for_status()
                for item in response.json().get("hits") or []:
                    if not isinstance(item, dict):
                        continue
                    image_url = _first_string(item, "largeImageURL", "webformatURL", "previewURL")
                    source_url = _string_or_none(item.get("pageURL"))
                    if image_url is None:
                        continue
                    candidates.append(
                        AssetCandidate(
                            candidate_id=f"pixabay_{item.get('id') or len(candidates) + 1}",
                            slot_id=slot.slot_id,
                            provider="pixabay",
                            asset_type="image",
                            preview_url=image_url,
                            source_url=source_url,
                            source_title=_string_or_none(item.get("tags")),
                            source_alt=_string_or_none(item.get("tags")),
                            author_name=_string_or_none(item.get("user")),
                            width=item.get("imageWidth")
                            if isinstance(item.get("imageWidth"), int)
                            else None,
                            height=item.get("imageHeight")
                            if isinstance(item.get("imageHeight"), int)
                            else None,
                            content_type="image/jpeg",
                            license_title="Pixabay Content License",
                            raw_metadata={
                                "pixabay_image_id": item.get("id"),
                                "image_source_url": image_url,
                                "tags": _string_or_none(item.get("tags")),
                                "license_policy": "pixabay_content_license",
                                "query": query,
                                "candidate_count": len(candidates) + 1,
                            },
                        )
                    )
            if not candidates:
                raise ValueError("pixabay_no_candidates")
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
                label="Pixabay 图库",
                variant="photo",
                metadata=_attribution_metadata(
                    provider="pixabay",
                    source_url=selected.candidate.source_url,
                    author_name=selected.candidate.author_name,
                    author_url=selected.candidate.author_url,
                    license_title="Pixabay Content License",
                    license_policy="pixabay_content_license",
                    attribution_required=False,
                    extra={"persistence_status": "mock_pixabay_generated"},
                ),
            )
        return await _download_candidate_image(
            service=self,
            slot=slot,
            selected=selected,
            provider="pixabay",
            license_title="Pixabay Content License",
            license_policy="pixabay_content_license",
            persistence_status="pixabay_downloaded",
        )

    def _stock_mock_candidate(self, *, slot: VisualSlotPlan, license_title: str) -> AssetCandidate:
        candidate = self._candidate(slot=slot)
        return candidate.model_copy(
            update={
                "source_url": f"https://{self.provider}.example.test/mock",
                "license_title": license_title,
                "raw_metadata": {
                    **candidate.raw_metadata,
                    "license_policy": "pixabay_content_license",
                    "image_source_url": f"mock://{self.provider}",
                },
            }
        )


class OpenverseImageSearchService(BaseImageService):
    provider = "openverse"
    asset_type = "image"
    required_entitlement = "stock_search"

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
                        "source_url": "https://openverse.org/image/mock",
                        "license_title": "CC0",
                        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
                        "attribution_required": False,
                        "raw_metadata": {
                            **candidate.raw_metadata,
                            "license": "cc0",
                            "license_policy": "openverse_cc",
                            "image_source_url": "mock://openverse",
                        },
                    }
                )
            ]
        allowed_licenses = [
            value.strip()
            for value in self.settings.openverse_allowed_licenses.split(",")
            if value.strip()
        ]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            candidates: list[AssetCandidate] = []
            for query in _openverse_queries(slot):
                response = await client.get(
                    f"{self.settings.openverse_api_base_url.rstrip('/')}/v1/images/",
                    params={
                        "q": query,
                        "page_size": 12,
                        "mature": "false",
                        "license": ",".join(allowed_licenses),
                    },
                )
                response.raise_for_status()
                for item in response.json().get("results") or []:
                    if not isinstance(item, dict):
                        continue
                    image_url = _string_or_none(item.get("url"))
                    if image_url is None:
                        continue
                    license_title = _string_or_none(item.get("license"))
                    candidates.append(
                        AssetCandidate(
                            candidate_id=f"openverse_{item.get('id') or len(candidates) + 1}",
                            slot_id=slot.slot_id,
                            provider="openverse",
                            asset_type="image",
                            preview_url=_string_or_none(item.get("thumbnail")) or image_url,
                            source_url=_string_or_none(item.get("foreign_landing_url")),
                            source_title=_string_or_none(item.get("title")),
                            source_alt=_string_or_none(item.get("title")),
                            author_name=_string_or_none(item.get("creator")),
                            author_url=_string_or_none(item.get("creator_url")),
                            license_title=license_title,
                            license_url=_string_or_none(item.get("license_url")),
                            attribution_required=license_title not in {"cc0", "pdm"},
                            raw_metadata={
                                "openverse_id": item.get("id"),
                                "source": _string_or_none(item.get("source")),
                                "license": license_title,
                                "license_policy": "openverse_cc",
                                "image_source_url": image_url,
                                "query": query,
                                "candidate_count": len(candidates) + 1,
                            },
                        )
                    )
            if not candidates:
                raise ValueError("openverse_no_candidates")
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
                label="Openverse 开放素材",
                variant="photo",
                metadata=_attribution_metadata(
                    provider="openverse",
                    source_url=selected.candidate.source_url,
                    author_name=selected.candidate.author_name,
                    author_url=selected.candidate.author_url,
                    license_title=selected.candidate.license_title or "CC0",
                    license_url=selected.candidate.license_url,
                    license_policy="openverse_cc",
                    attribution_required=selected.candidate.attribution_required,
                    extra={"persistence_status": "mock_openverse_generated"},
                ),
            )
        return await _download_candidate_image(
            service=self,
            slot=slot,
            selected=selected,
            provider="openverse",
            license_title=selected.candidate.license_title,
            license_policy="openverse_cc",
            persistence_status="openverse_downloaded",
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


class OpenAIImageGenerationService(BaseImageService):
    provider = "openai_image"
    asset_type = "image"
    required_entitlement = "ai_image_generation"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.openai_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="openai_api_key_missing",
            required_config="OPENAI_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        return [
            self._candidate(slot=slot).model_copy(
                update={
                    "content_type": f"image/{self.settings.openai_image_output_format}",
                    "raw_metadata": {
                        **self._candidate(slot=slot).raw_metadata,
                        "model": self.settings.openai_image_model or "gpt-image-1",
                        "license_policy": "generated_by_openai",
                    },
                }
            )
        ]

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        model = self.settings.openai_image_model or "gpt-image-1"
        output_format = _normalized_image_format(self.settings.openai_image_output_format)
        if self.settings.asset_provider_mock_mode:
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="OpenAI Images",
                variant="concept",
                metadata={
                    **_attribution_metadata(
                        provider="openai_image",
                        source_url=None,
                        author_name=None,
                        author_url=None,
                        license_title="generated_by_openai",
                        license_policy="generated_by_openai",
                        attribution_required=False,
                    ),
                    "model": model,
                    "prompt": slot.generation_prompt,
                    "output_format": output_format,
                    "quality": self.settings.openai_image_quality,
                    "moderation": self.settings.openai_image_moderation,
                    "persistence_status": "mock_openai_image_generated",
                },
            )
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise ValueError("openai_not_installed") from exc
        client = AsyncOpenAI(api_key=self.settings.openai_api_key)
        response = await client.images.generate(
            model=model,
            prompt=slot.generation_prompt,
            size=_size_for_aspect_ratio(slot.aspect_ratio),
            quality=self.settings.openai_image_quality,
            output_format=output_format,
        )
        image = response.data[0]
        if getattr(image, "b64_json", None):
            content = base64.b64decode(image.b64_json)
        elif getattr(image, "url", None):
            async with _client_or_existing(
                self.http_client,
                timeout=self.settings.asset_download_timeout_seconds,
            ) as http_client:
                download = await http_client.get(image.url)
                download.raise_for_status()
                content = download.content
        else:
            raise ValueError("openai_image_no_data")
        _ensure_size(content, self.settings.max_asset_bytes)
        return GeneratedAssetPayload(
            provider="openai_image",
            asset_type="image",
            content=content,
            content_type=f"image/{output_format}",
            extension=f".{output_format.replace('jpeg', 'jpg')}",
            source_url=None,
            author_name=None,
            author_url=None,
            metadata={
                **selected.candidate.raw_metadata,
                **_attribution_metadata(
                    provider="openai_image",
                    source_url=None,
                    author_name=None,
                    author_url=None,
                    license_title="generated_by_openai",
                    license_policy="generated_by_openai",
                    attribution_required=False,
                ),
                "visual_intent": slot.visual_intent,
                "prompt": slot.generation_prompt,
                "negative_prompt": slot.negative_prompt,
                "model": model,
                "quality": self.settings.openai_image_quality,
                "output_format": output_format,
                "moderation": self.settings.openai_image_moderation,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "openai_image_generated",
            },
        )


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
        render_options = _mermaid_render_options(slot=slot, settings=self.settings)
        output_format = render_options["output_format"]
        if self.settings.asset_provider_mock_mode:
            metadata = {
                "visual_intent": slot.visual_intent,
                "mermaid_source": source,
                "diagram_type": "flowchart",
                "render_options": render_options,
                "selected_candidate_id": selected.candidate.candidate_id,
                "match_score": selected.assessment.final_score,
                "selected_reason": selected.assessment.selected_reason,
                "persistence_status": "mock_mermaid_rendered",
            }
            if output_format != "svg":
                content = (
                    _render_mock_png()
                    if output_format == "png"
                    else _render_mock_pdf(title="Mermaid mock diagram")
                )
                return GeneratedAssetPayload(
                    provider="mermaid",
                    asset_type="diagram",
                    content=content,
                    content_type=_mermaid_content_type(output_format),
                    extension=f".{output_format}",
                    source_url=None,
                    author_name=None,
                    author_url=None,
                    metadata=metadata,
                )
            return self._svg_payload(
                slot=slot,
                selected=selected,
                label="Mermaid 流程图",
                variant="diagram",
                metadata=metadata,
            )
        _validate_mermaid_source(source)
        with tempfile.TemporaryDirectory() as temp_dir:
            input_path = Path(temp_dir) / "diagram.mmd"
            output_path = Path(temp_dir) / f"diagram.{output_format}"
            config_path = Path(temp_dir) / "mermaid-config.json"
            input_path.write_text(source, encoding="utf-8")
            config_path.write_text(
                json.dumps(_mermaid_cli_config(), ensure_ascii=False),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    self.settings.mermaid_cli_path,
                    "-i",
                    str(input_path),
                    "-o",
                    str(output_path),
                    "-c",
                    str(config_path),
                    "-t",
                    render_options["theme"],
                    "-b",
                    render_options["background"],
                    "-q",
                ],
                check=True,
                timeout=self.settings.mermaid_render_timeout_seconds,
                capture_output=True,
            )
            if output_format == "svg":
                content = sanitize_svg(output_path.read_text(encoding="utf-8")).encode("utf-8")
            else:
                content = output_path.read_bytes()
            _ensure_size(content, self.settings.max_asset_bytes)
        return GeneratedAssetPayload(
            provider="mermaid",
            asset_type="diagram",
            content=content,
            content_type=_mermaid_content_type(output_format),
            extension=f".{output_format}",
            source_url=None,
            author_name=None,
            author_url=None,
            metadata={
                "visual_intent": slot.visual_intent,
                "mermaid_source": source,
                "diagram_type": "flowchart",
                "render_options": render_options,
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
        payload: dict[str, Any] = {}
        icons: list[Any] | None = None
        selected_query: str | None = None
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            for query in _iconify_queries(slot):
                response = await client.get(
                    f"{self.settings.iconify_api_base_url.rstrip('/')}/search",
                    params={"query": query, "limit": 32},
                )
                response.raise_for_status()
                payload = response.json()
                icons = payload.get("icons") if isinstance(payload, dict) else None
                if isinstance(icons, list) and icons:
                    selected_query = query
                    break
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
                        "query": selected_query or slot.search_queries[0],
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


class LocalMemeTemplateService(BaseImageService):
    provider = "local_meme_template"
    asset_type = "image"
    required_entitlement = "meme_search"

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        return [
            self._candidate(slot=slot).model_copy(
                update={
                    "source_url": "local://meme-templates/default",
                    "source_title": "本地精选表情包模板",
                    "source_alt": slot.alt_text,
                    "license_title": "platform_curated_template",
                    "attribution_required": False,
                    "risk_flags": [],
                    "raw_metadata": {
                        **self._candidate(slot=slot).raw_metadata,
                        "meme_provider": "local_meme_template",
                        "template_id": "default_reaction",
                        "emotion_tags": slot.intent_tags,
                        "license_policy": "platform_curated_template",
                    },
                }
            )
        ]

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
            label="本地精选表情包",
            variant="meme",
            metadata={
                **_attribution_metadata(
                    provider="local_meme_template",
                    source_url=selected.candidate.source_url,
                    author_name=None,
                    author_url=None,
                    license_title="platform_curated_template",
                    license_policy="platform_curated_template",
                    attribution_required=False,
                ),
                "meme_provider": "local_meme_template",
                "template_id": selected.candidate.raw_metadata.get("template_id"),
                "emotion_tags": slot.intent_tags,
                "ugc_risk_level": "low",
                "persistence_status": "local_meme_template_rendered",
            },
        )


class ImgflipMemeService(BaseImageService):
    provider = "imgflip"
    asset_type = "image"
    required_entitlement = "meme_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or (
            self.settings.imgflip_username and self.settings.imgflip_password
        ):
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="imgflip_credentials_missing",
            required_config="IMGFLIP_USERNAME/IMGFLIP_PASSWORD",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            return [
                self._candidate(slot=slot).model_copy(
                    update={
                        "source_url": "https://imgflip.com/memegenerator/mock",
                        "source_title": "Imgflip meme template",
                        "license_title": "imgflip_template",
                        "raw_metadata": {
                            **self._candidate(slot=slot).raw_metadata,
                            "meme_provider": "imgflip",
                            "template_id": "181913649",
                            "license_policy": "imgflip_api_terms",
                        },
                    }
                )
            ]
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(
                f"{self.settings.imgflip_api_base_url.rstrip('/')}/get_memes"
            )
            response.raise_for_status()
            memes = response.json().get("data", {}).get("memes")
        if not isinstance(memes, list) or not memes:
            raise ValueError("imgflip_no_candidates")
        candidates: list[AssetCandidate] = []
        for index, item in enumerate(memes[:12]):
            if not isinstance(item, dict):
                continue
            template_id = _string_or_none(item.get("id"))
            image_url = _string_or_none(item.get("url"))
            if not template_id or not image_url:
                continue
            candidates.append(
                AssetCandidate(
                    candidate_id=f"imgflip_{template_id}",
                    slot_id=slot.slot_id,
                    provider="imgflip",
                    asset_type="image",
                    preview_url=image_url,
                    source_url=f"https://imgflip.com/memegenerator/{template_id}",
                    source_title=_string_or_none(item.get("name")),
                    source_alt=_string_or_none(item.get("name")),
                    width=item.get("width") if isinstance(item.get("width"), int) else None,
                    height=item.get("height") if isinstance(item.get("height"), int) else None,
                    content_type="image/jpeg",
                    license_title="imgflip_template",
                    raw_metadata={
                        "meme_provider": "imgflip",
                        "template_id": template_id,
                        "image_source_url": image_url,
                        "license_policy": "imgflip_api_terms",
                        "query": slot.search_queries[0],
                        "candidate_count": index + 1,
                    },
                )
            )
        if not candidates:
            raise ValueError("imgflip_no_valid_candidates")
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
                label="Imgflip 模板",
                variant="meme",
                metadata={
                    **_attribution_metadata(
                        provider="imgflip",
                        source_url=selected.candidate.source_url,
                        author_name=None,
                        author_url=None,
                        license_title="imgflip_template",
                        license_policy="imgflip_api_terms",
                        attribution_required=False,
                    ),
                    "meme_provider": "imgflip",
                    "template_id": selected.candidate.raw_metadata.get("template_id"),
                    "ugc_risk_level": "medium",
                    "persistence_status": "mock_imgflip_generated",
                },
            )
        template_id = _string_or_none(selected.candidate.raw_metadata.get("template_id"))
        if template_id is None:
            raise ValueError("imgflip_missing_template_id")
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.post(
                f"{self.settings.imgflip_api_base_url.rstrip('/')}/caption_image",
                data={
                    "template_id": template_id,
                    "username": self.settings.imgflip_username or "",
                    "password": self.settings.imgflip_password or "",
                    "text0": slot.caption[:80],
                    "text1": slot.visual_intent[:80],
                },
            )
            response.raise_for_status()
            image_url = _string_or_none(response.json().get("data", {}).get("url"))
            if image_url is None:
                raise ValueError("imgflip_no_generated_url")
            return await _download_candidate_image(
                service=self,
                slot=slot,
                selected=selected.model_copy(
                    update={
                        "candidate": selected.candidate.model_copy(
                            update={
                                "preview_url": image_url,
                                "raw_metadata": {
                                    **selected.candidate.raw_metadata,
                                    "image_source_url": image_url,
                                },
                            }
                        )
                    }
                ),
                provider="imgflip",
                license_title="imgflip_template",
                license_policy="imgflip_api_terms",
                persistence_status="imgflip_generated",
            )


class GiphyMemeService(BaseImageService):
    provider = "giphy"
    asset_type = "image"
    required_entitlement = "meme_search"

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        allowed = await super().is_available(context)
        if not allowed.available:
            return allowed
        if self.settings.asset_provider_mock_mode or self.settings.giphy_api_key:
            return ServiceAvailability(available=True)
        return ServiceAvailability(
            available=False,
            reason="giphy_api_key_missing",
            required_config="GIPHY_API_KEY",
        )

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        if self.settings.asset_provider_mock_mode:
            return [
                self._candidate(slot=slot).model_copy(
                    update={
                        "source_url": "https://giphy.com/gifs/mock",
                        "source_title": "GIPHY reaction",
                        "license_title": "giphy_api_terms",
                        "safety_labels": ["g"],
                        "raw_metadata": {
                            **self._candidate(slot=slot).raw_metadata,
                            "meme_provider": "giphy",
                            "rating": "g",
                            "is_animated": True,
                            "static_derivative_required": True,
                            "license_policy": "giphy_api_terms",
                        },
                    }
                )
            ]
        query = _compact_meme_query(
            slot=slot,
            suffix="reaction",
            max_chars=_GIPHY_SEARCH_QUERY_MAX_CHARS,
        )
        async with _client_or_existing(
            self.http_client,
            timeout=self.settings.asset_download_timeout_seconds,
        ) as client:
            response = await client.get(
                f"{self.settings.giphy_api_base_url.rstrip('/')}/gifs/search",
                params={
                    "api_key": self.settings.giphy_api_key or "",
                    "q": query,
                    "limit": 12,
                    "rating": "g",
                    "lang": "zh",
                },
            )
            response.raise_for_status()
            items = response.json().get("data")
        if not isinstance(items, list) or not items:
            raise ValueError("giphy_no_candidates")
        candidates: list[AssetCandidate] = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            images = item.get("images")
            if not isinstance(images, dict):
                continue
            still = _giphy_still_url(images)
            if still is None:
                continue
            candidates.append(
                AssetCandidate(
                    candidate_id=f"giphy_{item.get('id') or index + 1}",
                    slot_id=slot.slot_id,
                    provider="giphy",
                    asset_type="image",
                    preview_url=still,
                    source_url=_string_or_none(item.get("url")),
                    source_title=_string_or_none(item.get("title")),
                    source_alt=_string_or_none(item.get("title")),
                    author_name=_string_or_none(item.get("username")),
                    content_type="image/webp",
                    license_title="giphy_api_terms",
                    safety_labels=[_string_or_none(item.get("rating")) or "g"],
                    raw_metadata={
                        "meme_provider": "giphy",
                        "giphy_id": item.get("id"),
                        "rating": _string_or_none(item.get("rating")) or "g",
                        "image_source_url": still,
                        "static_derivative_required": True,
                        "license_policy": "giphy_api_terms",
                        "query": query,
                        "candidate_count": len(candidates) + 1,
                    },
                )
            )
        if not candidates:
            raise ValueError("giphy_no_valid_candidates")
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
                label="GIPHY",
                variant="meme",
                metadata={
                    **_attribution_metadata(
                        provider="giphy",
                        source_url=selected.candidate.source_url,
                        author_name=selected.candidate.author_name,
                        author_url=None,
                        license_title="giphy_api_terms",
                        license_policy="giphy_api_terms",
                        attribution_required=False,
                    ),
                    "meme_provider": "giphy",
                    "rating": selected.candidate.raw_metadata.get("rating", "g"),
                    "static_derivative_required": True,
                    "ugc_risk_level": "medium",
                    "persistence_status": "mock_giphy_generated",
                },
            )
        return await _download_candidate_image(
            service=self,
            slot=slot,
            selected=selected,
            provider="giphy",
            license_title="giphy_api_terms",
            license_policy="giphy_api_terms",
            persistence_status="giphy_downloaded",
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
                            "meme_query": _compact_meme_query(slot=slot, suffix="meme"),
                        },
                    }
                )
            ]
        query = _compact_meme_query(slot=slot, suffix="meme reaction image")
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
        if self.ai_client is not None and not self.settings.asset_provider_mock_mode:
            payload = await self._generate_ai_svg_payload(slot=slot, selected=selected)
            if payload is not None:
                return payload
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

    async def _generate_ai_svg_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
    ) -> GeneratedAssetPayload | None:
        try:
            result = await self.ai_client.complete_json(
                model=self.settings.deepseek_model_fast,
                messages=_ai_svg_messages(slot),
                fallback={"svg": "", "design_summary": ""},
                temperature=0.45,
            )
        except Exception:
            return None

        if not isinstance(result, dict):
            return None
        svg = _extract_svg_code(result.get("svg"))
        if svg is None:
            return None
        svg = _repair_svg_xml_text(svg)
        svg = _strip_svg_emoji_symbols(svg)
        if not _is_valid_svg_xml(svg):
            return None
        try:
            content = sanitize_svg(svg).encode("utf-8")
            _ensure_size(content, self.settings.max_asset_bytes)
        except ValueError:
            return None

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
                "diagram_kind": slot.provider_constraints.get("diagram_kind", "concept"),
                "persistence_status": "ai_svg_generated",
                "generation_mode": "ai_svg",
                "ai_model": self.settings.deepseek_model_fast,
                "design_summary": _string_or_none(result.get("design_summary")),
            },
        )


async def _download_candidate_image(
    *,
    service: BaseImageService,
    slot: VisualSlotPlan,
    selected: SelectedAssetCandidate,
    provider: str,
    license_title: str | None,
    license_policy: str,
    persistence_status: str,
) -> GeneratedAssetPayload:
    image_url = _string_or_none(selected.candidate.raw_metadata.get("image_source_url"))
    image_url = image_url or selected.candidate.preview_url
    if image_url is None:
        raise ValueError(f"{provider}_missing_image_url")
    ensure_public_http_url(image_url)
    async with _client_or_existing(
        service.http_client,
        timeout=service.settings.asset_download_timeout_seconds,
    ) as client:
        response = await client.get(image_url)
        response.raise_for_status()
        content = response.content
    content_type = _ensure_downloaded_image_response(
        response=response,
        content=content,
        max_bytes=service.settings.max_asset_bytes,
    )
    extension = _extension_from_response(response, image_url)
    return GeneratedAssetPayload(
        provider=provider,
        asset_type=service.asset_type,
        content=content,
        content_type=content_type,
        extension=extension,
        source_url=selected.candidate.source_url,
        author_name=selected.candidate.author_name,
        author_url=selected.candidate.author_url,
        metadata={
            **selected.candidate.raw_metadata,
            **_attribution_metadata(
                provider=provider,
                source_url=selected.candidate.source_url,
                author_name=selected.candidate.author_name,
                author_url=selected.candidate.author_url,
                license_title=license_title,
                license_url=selected.candidate.license_url,
                license_policy=license_policy,
                attribution_required=selected.candidate.attribution_required,
            ),
            "image_source_url": image_url,
            "visual_intent": slot.visual_intent,
            "search_queries": slot.search_queries,
            "selected_candidate_id": selected.candidate.candidate_id,
            "match_score": selected.assessment.final_score,
            "selected_reason": selected.assessment.selected_reason,
            "persistence_status": persistence_status,
        },
    )


def _attribution_metadata(
    *,
    provider: str,
    source_url: str | None,
    author_name: str | None,
    author_url: str | None,
    license_title: str | None,
    license_policy: str,
    attribution_required: bool,
    license_url: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    attribution_text = None
    if attribution_required and author_name:
        attribution_text = f"{author_name} / {provider}"
    return {
        "license_policy": license_policy,
        "license_title": license_title,
        "license_url": license_url,
        "attribution": {
            "provider": provider,
            "source_url": source_url,
            "author_name": author_name,
            "author_url": author_url,
            "license_title": license_title,
            "license_url": license_url,
            "license_policy": license_policy,
            "attribution_required": attribution_required,
            "attribution_text": attribution_text,
            "verification_status": "trusted_provider",
        },
        **(extra or {}),
    }


def _author_from_unsplash_user(user: Any) -> tuple[str | None, str | None]:
    if not isinstance(user, dict):
        return None, None
    links = user.get("links")
    author_url = _string_or_none(links.get("html")) if isinstance(links, dict) else None
    return _string_or_none(user.get("name")), author_url


def _pixabay_image_type(slot: VisualSlotPlan) -> str:
    if slot.style_preset and "illustration" in slot.style_preset:
        return "illustration"
    if slot.visual_type == "concept_svg":
        return "vector"
    return "photo"


def _normalized_image_format(value: str) -> str:
    normalized = value.strip().lower()
    if normalized in {"jpg", "jpeg"}:
        return "jpeg"
    if normalized in {"png", "webp"}:
        return normalized
    return "png"


def _size_for_aspect_ratio(aspect_ratio: str) -> str:
    if aspect_ratio in {"1:1", "square"}:
        return "1024x1024"
    if aspect_ratio in {"3:4", "4:5", "portrait", "9:16"}:
        return "1024x1536"
    return "1536x1024"


def _giphy_still_url(images: dict[str, Any]) -> str | None:
    for key in ("downsized_still", "fixed_width_still", "original_still"):
        value = images.get(key)
        if isinstance(value, dict):
            url = _string_or_none(value.get("url"))
            if url:
                return url
    return None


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


def _mermaid_render_options(*, slot: VisualSlotPlan, settings: Settings) -> dict[str, str]:
    raw = slot.provider_constraints.get("render_options")
    options = raw if isinstance(raw, dict) else {}
    publish_context = str(slot.publish_context or options.get("render_for") or "editor")
    output_format = str(options.get("output_format") or "").strip().lower()
    if not output_format:
        output_format = (
            settings.mermaid_publish_output_format
            if publish_context == "publish"
            else settings.mermaid_default_output_format
        )
    if output_format not in {"svg", "png", "pdf"}:
        output_format = "svg"
    theme = str(options.get("theme") or "neutral")
    if theme not in {"default", "neutral", "dark", "forest"}:
        theme = "neutral"
    background = str(options.get("background") or "transparent")
    return {
        "output_format": output_format,
        "theme": theme,
        "background": background,
        "render_for": publish_context,
    }


def _mermaid_cli_config() -> dict[str, Any]:
    return {
        "htmlLabels": False,
        "securityLevel": "strict",
    }


def _mermaid_content_type(output_format: str) -> str:
    return {
        "svg": "image/svg+xml",
        "png": "image/png",
        "pdf": "application/pdf",
    }.get(output_format, "image/svg+xml")


def _render_mock_png(*, width: int = 960, height: int = 540) -> bytes:
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            stripe = 18 if (x // 120 + y // 90) % 2 else 0
            row.extend((230 - stripe, 242 - stripe, 255))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )


def _render_mock_pdf(*, title: str) -> bytes:
    safe_title = title.replace("(", "").replace(")", "")
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 344] "
        b"/Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Length {55 + len(safe_title)} >> stream\n".encode()
        + f"BT /F1 18 Tf 72 240 Td ({safe_title}) Tj ET\n".encode()
        + b"endstream endobj\n"
        b"trailer << /Root 1 0 R >>\n%%EOF\n"
    )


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


def _compact_meme_query(
    *,
    slot: VisualSlotPlan,
    suffix: str,
    max_chars: int = _MEME_SEARCH_QUERY_MAX_CHARS,
) -> str:
    base_queries = _queries(slot)
    base = base_queries[0] if base_queries else slot.visual_intent
    tokens = [
        token.strip()
        for token in re.split(r"[\s,，。；;:：、（）()\[\]【】\"'“”‘’]+", base)
        if token.strip()
    ]
    compact = " ".join(dict.fromkeys(tokens)) or base.strip() or slot.visual_intent.strip()
    suffix = suffix.strip()
    max_base_length = max(10, max_chars - len(suffix) - 1)
    if len(compact) > max_base_length:
        compact = compact[:max_base_length].rstrip()
    return f"{compact} {suffix}".strip()


def _iconify_queries(slot: VisualSlotPlan) -> list[str]:
    values = _queries(slot)
    for source in [*values, slot.visual_intent, slot.alt_text]:
        for token in re.split(r"[\s,，。；;:：、（）()\[\]【】\"'“”‘’]+", source):
            token = token.strip().lower()
            if len(token) >= 3 and re.search(r"[a-z]", token):
                values.append(token)
    return list(dict.fromkeys(values))[:8]


def _ai_svg_messages(slot: VisualSlotPlan) -> list[dict[str, str]]:
    keywords = "、".join(slot.must_include[:8]) if slot.must_include else "无"
    avoid = "、".join(slot.must_avoid[:8]) if slot.must_avoid else "水印、商标、无关装饰"
    queries = "；".join(_queries(slot))
    system = (
        "你是资深中文信息图设计师和 SVG 工程师。"
        "你只返回 JSON 对象，字段必须包含 svg 和 design_summary。"
        "svg 字段必须是完整、可独立渲染的 SVG 代码，不能使用 Markdown。"
    )
    user = (
        "请为文章段落生成一张和内容强相关的原创 SVG 信息图。\n"
        "硬性要求：\n"
        "- SVG 尺寸为 1200x675，包含 xmlns、width、height、viewBox、role 和 aria-label。\n"
        "- 只能使用 SVG 基础元素，例如 rect、circle、path、line、polyline、text、g。\n"
        "- 禁止 script、foreignObject、iframe、object、embed、on* 事件、"
        "外链图片、外部字体和 javascript:。\n"
        "- 不要使用 emoji、Unicode 图标或字符画当作图形元素，图形元素必须由 SVG 基础形状绘制。\n"
        "- 画面必须围绕文章段落中的主体、动作和关系设计，不要生成通用背景卡片。\n"
        "- 使用 3 到 6 个简短中文标签，标签必须来自或贴近段落内容。\n"
        "- 标题、图形结构和视觉层次要对应配图意图，避免重复模板。\n"
        "- 文本要放在安全区域内，不要溢出画布。\n\n"
        f"段落内容：{slot.paragraph_excerpt}\n"
        f"配图意图：{slot.visual_intent}\n"
        f"图片标题：{slot.caption}\n"
        f"替代文本：{slot.alt_text}\n"
        f"检索关键词：{queries}\n"
        f"必须体现：{keywords}\n"
        f"必须避免：{avoid}\n"
        f"期望风格：{slot.style_preset or '清晰、现代、适合中文长文'}\n"
        f"画面比例：{slot.aspect_ratio}\n"
        "返回 JSON 示例："
        "{\"svg\":\"<svg ...></svg>\",\"design_summary\":\"一句话说明设计如何贴合段落\"}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _extract_svg_code(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    fence = re.fullmatch(r"```(?:svg|xml)?\s*(?P<body>.*?)\s*```", text, re.DOTALL)
    if fence is not None:
        text = fence.group("body").strip()
    match = re.search(r"<svg\b.*?</svg>", text, re.IGNORECASE | re.DOTALL)
    if match is None:
        return None
    svg = match.group(0).strip()
    if not re.search(r"<svg\b[^>]*\bxmlns=", svg, re.IGNORECASE):
        svg = re.sub(r"<svg\b", '<svg xmlns="http://www.w3.org/2000/svg"', svg, count=1)
    return svg


def _strip_svg_emoji_symbols(svg: str) -> str:
    return _SVG_EMOJI_PATTERN.sub("", svg)


def _repair_svg_xml_text(svg: str) -> str:
    repaired = re.sub(
        r"<(?!(?:/?[A-Za-z][A-Za-z0-9:._-]*(?:\s|/?>)|!--|!\[CDATA\[|\?xml))",
        "&lt;",
        svg,
    )
    return re.sub(
        r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9A-Fa-f]+;)",
        "&amp;",
        repaired,
    )


def _is_valid_svg_xml(svg: str) -> bool:
    try:
        root = ElementTree.fromstring(svg)
    except ElementTree.ParseError:
        return False
    return root.tag == "svg" or root.tag.endswith("}svg")


def _queries(slot: VisualSlotPlan) -> list[str]:
    values: list[str] = []
    for value in slot.search_queries + slot.must_include:
        normalized = " ".join(value.split()).strip()
        if normalized and normalized.lower() not in {item.lower() for item in values}:
            values.append(normalized)
    return values[:5] or [slot.visual_intent]


def _openverse_queries(slot: VisualSlotPlan) -> list[str]:
    return _dedupe_query_values([*_queries(slot), *_semantic_openverse_fallback_queries(slot)])[:8]


def _semantic_openverse_fallback_queries(slot: VisualSlotPlan) -> list[str]:
    text = " ".join(
        [
            slot.visual_intent,
            slot.paragraph_excerpt or "",
            " ".join(slot.search_queries),
            " ".join(slot.must_include),
        ]
    ).lower()
    queries: list[str] = []
    if "knowledge" in text or "知识" in text:
        queries.extend(["knowledge management", "team knowledge base"])
    if "workflow" in text or "流程" in text or "复盘" in text or "行动" in text:
        queries.extend(["workflow", "office collaboration", "productivity workspace"])
    if "dashboard" in text or "仪表盘" in text or "数据" in text:
        queries.extend(["analytics dashboard", "data dashboard"])
    return queries


def _dedupe_query_values(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = " ".join(value.split()).strip()
        key = normalized.lower()
        if normalized and key not in seen:
            result.append(normalized)
            seen.add(key)
    return result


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
