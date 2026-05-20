from __future__ import annotations

import html
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.schemas import AssetCandidate, AssetSlot, SelectedAssetCandidate, VisualSlotPlan
from app.core.config import Settings
from app.services.asset_selection import AssetSelector

_SAFE_PATH_PART_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_ASCII_WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9-]*")
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_MAX_PEXELS_QUERIES_PER_SLOT = 5
_QUERY_NOISE_WORDS = {
    "chart",
    "charts",
    "comparison",
    "comparisons",
    "diagram",
    "diagrams",
    "data",
    "infographic",
    "infographics",
    "visualization",
    "visualisation",
    "illustration",
    "illustrations",
    "painting",
    "paintings",
    "style",
    "styles",
    "photo",
    "photos",
    "image",
    "images",
    "picture",
    "pictures",
    "show",
    "display",
}
_ZH_TO_EN_KEYWORDS = (
    ("东北虎", "siberian tiger"),
    ("孟加拉虎", "bengal tiger"),
    ("老虎", "tiger"),
    ("狮子", "lion"),
    ("非洲狮", "african lion"),
    ("斗兽场", "Colosseum"),
    ("古罗马", "ancient Rome"),
    ("罗马", "Rome"),
    ("深圳湾", "Shenzhen Bay Park"),
    ("腾讯滨海大厦", "Tencent Seafront Towers"),
    ("腾讯", "Tencent"),
    ("平安金融中心", "Ping An Finance Center"),
    ("海滨栈道", "coastal promenade"),
    ("玻璃幕墙", "glass facade"),
    ("连廊", "skybridge"),
)


@dataclass(frozen=True)
class GeneratedAsset:
    provider: str
    asset_type: str
    storage_url: str
    source_url: str | None
    metadata: dict[str, Any]


class AssetGenerator:
    def __init__(
        self,
        *,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.http_client = http_client

    async def generate(self, *, run_id: str, slot: AssetSlot) -> GeneratedAsset:
        visual_slot = _visual_slot_from_asset_slot(slot)
        try:
            candidates = await self.collect_candidates(slot=visual_slot)
            selected = AssetSelector().select_best(slot=visual_slot, candidates=candidates)
            if not selected.assessment.passed and slot.provider == "pexels":
                return self._generate_svg_asset(
                    run_id=run_id,
                    slot=visual_slot,
                    fallback_reason="low_match_score",
                )
            return await self.persist_selected(
                run_id=run_id,
                slot=visual_slot,
                selected=selected,
            )
        except Exception as exc:
            return self._generate_svg_asset(
                run_id=run_id,
                slot=visual_slot,
                fallback_reason=type(exc).__name__,
            )

    async def collect_candidates(self, *, slot: VisualSlotPlan) -> list[AssetCandidate]:
        provider = _preferred_provider(slot)
        if provider == "pexels" and self.settings.pexels_api_key:
            return await self._collect_pexels_candidates(slot=slot)
        return [
            AssetCandidate(
                candidate_id=f"{slot.slot_id}_svg_fallback",
                slot_id=slot.slot_id,
                provider="svg",
                asset_type="svg",
                source_title=slot.caption,
                source_alt=slot.alt_text,
                raw_metadata={
                    "persistence_status": "candidate_generated_svg",
                    "candidate_count": 1,
                },
            )
        ]

    async def persist_selected(
        self,
        *,
        run_id: str,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
    ) -> GeneratedAsset:
        if selected.candidate.provider == "pexels":
            return await self._persist_pexels_candidate(
                run_id=run_id,
                slot=slot,
                selected=selected,
            )
        return self._generate_svg_asset(
            run_id=run_id,
            slot=slot,
            selection=selected,
        )

    async def persist_first_available(
        self,
        *,
        run_id: str,
        slot: VisualSlotPlan,
        ranked_candidates: list[SelectedAssetCandidate],
    ) -> tuple[GeneratedAsset, SelectedAssetCandidate, list[str]]:
        if not ranked_candidates:
            raise ValueError("asset_no_ranked_candidates")

        errors: list[str] = []
        for selected in ranked_candidates:
            try:
                generated_asset = await self.persist_selected(
                    run_id=run_id,
                    slot=slot,
                    selected=selected,
                )
                if errors:
                    generated_asset.metadata["persistence_fallback_errors"] = errors
                return generated_asset, selected, errors
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"{selected.candidate.candidate_id}:{type(exc).__name__}")

        fallback = self._generate_svg_asset(
            run_id=run_id,
            slot=slot,
            fallback_reason="all_real_image_candidates_failed",
            selection=ranked_candidates[0],
        )
        fallback.metadata["persistence_fallback_errors"] = errors
        return fallback, ranked_candidates[0], errors

    async def _generate_pexels_asset(self, *, run_id: str, slot: AssetSlot) -> GeneratedAsset:
        if self.http_client is not None:
            return await self._generate_pexels_asset_with_client(
                client=self.http_client,
                run_id=run_id,
                slot=slot,
            )

        async with httpx.AsyncClient(
            timeout=self.settings.asset_download_timeout_seconds,
            follow_redirects=True,
        ) as client:
            return await self._generate_pexels_asset_with_client(
                client=client,
                run_id=run_id,
                slot=slot,
            )

    async def _generate_pexels_asset_with_client(
        self,
        *,
        client: httpx.AsyncClient,
        run_id: str,
        slot: AssetSlot,
    ) -> GeneratedAsset:
        response = await client.get(
            f"{self.settings.pexels_api_base_url.rstrip('/')}/v1/search",
            headers={"Authorization": self.settings.pexels_api_key or ""},
            params={
                "query": slot.query,
                "orientation": "landscape",
                "locale": "zh-CN",
                "page": 1,
                "per_page": 1,
            },
        )
        response.raise_for_status()
        payload = response.json()
        photos = payload.get("photos")
        if not isinstance(photos, list) or not photos:
            raise ValueError("pexels_no_photos")

        photo = photos[0]
        if not isinstance(photo, dict):
            raise ValueError("pexels_invalid_photo")
        src = photo.get("src")
        if not isinstance(src, dict):
            raise ValueError("pexels_missing_src")

        image_url = _first_string(src, "large", "large2x", "original", "landscape")
        if image_url is None:
            raise ValueError("pexels_missing_image_url")

        image_response = await client.get(image_url)
        image_response.raise_for_status()
        image_bytes = image_response.content
        if len(image_bytes) > _MAX_IMAGE_BYTES:
            raise ValueError("pexels_image_too_large")

        extension = _extension_from_response(image_response, image_url)
        storage_url, file_path = self._local_asset_path(
            run_id=run_id,
            slot_id=slot.id,
            extension=extension,
        )
        file_path.write_bytes(image_bytes)

        return GeneratedAsset(
            provider="pexels",
            asset_type="image",
            storage_url=storage_url,
            source_url=_string_or_none(photo.get("url")),
            metadata={
                "slot_id": slot.id,
                "section_id": slot.section_id,
                "alt_text": _string_or_none(photo.get("alt")) or slot.alt_text,
                "caption": slot.caption,
                "persistence_status": "local_downloaded",
                "candidate_count": len(photos),
                "pexels_photo_id": photo.get("id"),
                "photographer": _string_or_none(photo.get("photographer")),
                "photographer_url": _string_or_none(photo.get("photographer_url")),
                "image_source_url": image_url,
                "fallback_from_provider": slot.provider if slot.provider != "pexels" else None,
            },
        )

    async def _collect_pexels_candidates(self, *, slot: VisualSlotPlan) -> list[AssetCandidate]:
        if self.http_client is not None:
            return await self._collect_pexels_candidates_with_client(
                client=self.http_client,
                slot=slot,
            )

        async with httpx.AsyncClient(
            timeout=self.settings.asset_download_timeout_seconds,
            follow_redirects=True,
        ) as client:
            return await self._collect_pexels_candidates_with_client(client=client, slot=slot)

    async def _collect_pexels_candidates_with_client(
        self,
        *,
        client: httpx.AsyncClient,
        slot: VisualSlotPlan,
    ) -> list[AssetCandidate]:
        candidates: list[AssetCandidate] = []
        seen_source_urls: set[str] = set()
        for query in _pexels_queries_for_slot(slot):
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
            payload = response.json()
            photos = payload.get("photos")
            if not isinstance(photos, list):
                continue
            for photo in photos:
                if not isinstance(photo, dict):
                    continue
                src = photo.get("src")
                if not isinstance(src, dict):
                    continue
                image_url = _first_string(src, "large", "landscape", "large2x", "original")
                source_url = _string_or_none(photo.get("url"))
                if image_url is None or source_url is None or source_url in seen_source_urls:
                    continue
                seen_source_urls.add(source_url)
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
                        width=photo.get("width") if isinstance(photo.get("width"), int) else None,
                        height=(
                            photo.get("height") if isinstance(photo.get("height"), int) else None
                        ),
                        avg_color=_string_or_none(photo.get("avg_color")),
                        raw_metadata={
                            "pexels_photo_id": photo.get("id"),
                            "image_source_url": image_url,
                            "photographer": _string_or_none(photo.get("photographer")),
                            "photographer_url": _string_or_none(photo.get("photographer_url")),
                            "candidate_count": len(photos),
                            "query": query,
                        },
                    )
                )
        if not candidates:
            raise ValueError("pexels_no_candidates")
        return candidates

    async def _persist_pexels_candidate(
        self,
        *,
        run_id: str,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
    ) -> GeneratedAsset:
        candidate = selected.candidate
        image_url = _string_or_none(candidate.raw_metadata.get("image_source_url"))
        if image_url is None:
            image_url = candidate.preview_url
        if image_url is None:
            raise ValueError("pexels_missing_image_url")
        if self.http_client is not None:
            return await self._download_selected_pexels_candidate(
                client=self.http_client,
                run_id=run_id,
                slot=slot,
                selected=selected,
                image_url=image_url,
            )

        async with httpx.AsyncClient(
            timeout=self.settings.asset_download_timeout_seconds,
            follow_redirects=True,
        ) as client:
            return await self._download_selected_pexels_candidate(
                client=client,
                run_id=run_id,
                slot=slot,
                selected=selected,
                image_url=image_url,
            )

    async def _download_selected_pexels_candidate(
        self,
        *,
        client: httpx.AsyncClient,
        run_id: str,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        image_url: str,
    ) -> GeneratedAsset:
        image_response = await client.get(image_url)
        image_response.raise_for_status()
        image_bytes = image_response.content
        if len(image_bytes) > _MAX_IMAGE_BYTES:
            raise ValueError("pexels_image_too_large")

        extension = _extension_from_response(image_response, image_url)
        storage_url, file_path = self._local_asset_path(
            run_id=run_id,
            slot_id=slot.slot_id,
            extension=extension,
        )
        file_path.write_bytes(image_bytes)

        return GeneratedAsset(
            provider="pexels",
            asset_type="image",
            storage_url=storage_url,
            source_url=selected.candidate.source_url,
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
                "persistence_status": "local_downloaded",
                "candidate_count": selected.candidate.raw_metadata.get("candidate_count", 1),
            },
        )

    def _generate_svg_asset(
        self,
        *,
        run_id: str,
        slot: AssetSlot | VisualSlotPlan,
        fallback_reason: str | None = None,
        selection: SelectedAssetCandidate | None = None,
    ) -> GeneratedAsset:
        storage_url, file_path = self._local_asset_path(
            run_id=run_id,
            slot_id=_slot_id(slot),
            extension=".svg",
        )
        file_path.write_text(_render_concept_svg(slot), encoding="utf-8")
        metadata = {
            "slot_id": _slot_id(slot),
            "section_id": slot.section_id,
            "target_block_id": getattr(slot, "target_block_id", None),
            "paragraph_index": getattr(slot, "paragraph_index", None),
            "anchor_hash": getattr(slot, "anchor_hash", None),
            "placement_kind": getattr(slot, "placement_kind", "inline"),
            "insertion_rule": getattr(slot, "insertion_rule", "after_paragraph"),
            "visual_intent": getattr(slot, "visual_intent", getattr(slot, "intent", "")),
            "search_queries": getattr(slot, "search_queries", [getattr(slot, "query", "")]),
            "alt_text": slot.alt_text,
            "caption": slot.caption,
            "persistence_status": "local_generated_svg",
            "candidate_count": 1,
            "fallback_from_provider": (
                _preferred_provider(slot) if _preferred_provider(slot) != "svg" else None
            ),
        }
        if selection is not None:
            metadata.update(
                {
                    "selected_candidate_id": selection.candidate.candidate_id,
                    "match_score": selection.assessment.final_score,
                    "selected_reason": selection.assessment.selected_reason,
                }
            )
        if fallback_reason:
            metadata["fallback_reason"] = fallback_reason
        return GeneratedAsset(
            provider="svg",
            asset_type="svg",
            storage_url=storage_url,
            source_url=None,
            metadata=metadata,
        )

    def _local_asset_path(
        self,
        *,
        run_id: str,
        slot_id: str,
        extension: str,
    ) -> tuple[str, Path]:
        safe_run_id = _safe_path_part(run_id)
        safe_slot_id = _safe_path_part(slot_id)
        assets_dir = resolve_generated_assets_dir(self.settings)
        run_dir = assets_dir / safe_run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{safe_slot_id}{extension}"
        url_path = self.settings.generated_assets_url_path.rstrip("/")
        return f"{url_path}/{safe_run_id}/{file_name}", run_dir / file_name


def resolve_generated_assets_dir(settings: Settings) -> Path:
    assets_dir = Path(settings.generated_assets_dir)
    if assets_dir.is_absolute():
        return assets_dir
    return Path.cwd() / assets_dir


def _render_concept_svg(slot: AssetSlot) -> str:
    title = _escape_svg_text(slot.caption)
    intent = _escape_svg_text(getattr(slot, "visual_intent", getattr(slot, "intent", "")))
    queries = getattr(slot, "search_queries", None)
    query = _escape_svg_text((queries[0] if queries else getattr(slot, "query", "")) or "")
    alt_text = _escape_svg_text(slot.alt_text)
    lines = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="675" '
            f'viewBox="0 0 1200 675" role="img" aria-label="{alt_text}">'
        ),
        '  <rect width="1200" height="675" fill="#f8fafc"/>',
        (
            '  <rect x="72" y="70" width="1056" height="535" rx="28" '
            'fill="#ffffff" stroke="#cbd5e1" stroke-width="3"/>'
        ),
        (
            '  <path d="M170 438 C278 300 390 516 498 356 '
            'C618 180 746 382 872 238 C940 160 1002 172 1060 220" '
            'fill="none" stroke="#2563eb" stroke-width="14" stroke-linecap="round"/>'
        ),
        '  <circle cx="226" cy="390" r="34" fill="#14b8a6"/>',
        '  <circle cx="504" cy="356" r="34" fill="#f59e0b"/>',
        '  <circle cx="872" cy="238" r="34" fill="#ef4444"/>',
        (
            '  <text x="120" y="160" fill="#0f172a" '
            'font-family="Arial, sans-serif" font-size="44" font-weight="700">'
            f"{title}</text>"
        ),
        (
            '  <text x="120" y="232" fill="#475569" '
            f'font-family="Arial, sans-serif" font-size="28">{intent}</text>'
        ),
        (
            '  <text x="120" y="552" fill="#64748b" '
            f'font-family="Arial, sans-serif" font-size="22">Query: {query}</text>'
        ),
        "</svg>",
    ]
    return "\n".join(lines) + "\n"


def _escape_svg_text(value: str) -> str:
    return html.escape(value[:160], quote=True)


def _safe_path_part(value: str) -> str:
    cleaned = _SAFE_PATH_PART_RE.sub("_", value).strip("_")
    return cleaned or "asset"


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
    if extension in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        return extension

    suffix = Path(urlparse(image_url).path).suffix.lower()
    if suffix in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        return ".jpg" if suffix == ".jpeg" else suffix
    return ".jpg"


def _visual_slot_from_asset_slot(slot: AssetSlot) -> VisualSlotPlan:
    return VisualSlotPlan(
        slot_id=slot.id,
        section_id=slot.section_id,
        target_block_id=f"{slot.section_id}_p1",
        paragraph_index=1,
        anchor_hash="legacy",
        paragraph_excerpt=slot.intent,
        visual_intent=slot.intent,
        visual_type="real_photo" if slot.provider == "pexels" else "concept_svg",
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[slot.query],
        generation_prompt=slot.query,
        negative_prompt=None,
        alt_text=slot.alt_text,
        caption=slot.caption,
        provider_preference=[slot.provider],
        aspect_ratio="16:9",
        match_threshold=70,
        priority=slot.priority,
    )


def _preferred_provider(slot: AssetSlot | VisualSlotPlan) -> str:
    if isinstance(slot, VisualSlotPlan):
        return slot.provider_preference[0] if slot.provider_preference else "svg"
    return slot.provider


def _slot_id(slot: AssetSlot | VisualSlotPlan) -> str:
    return slot.slot_id if isinstance(slot, VisualSlotPlan) else slot.id


def _orientation_for_slot(slot: VisualSlotPlan) -> str:
    if slot.aspect_ratio in {"1:1", "square"}:
        return "square"
    if slot.aspect_ratio in {"3:4", "4:5", "portrait"}:
        return "portrait"
    return "landscape"


def _pexels_queries_for_slot(slot: VisualSlotPlan) -> list[str]:
    queries: list[str] = []
    for query in slot.search_queries:
        _append_query(queries, query)
        _append_query(queries, _simplify_photo_query(query))
    _append_query(queries, _keyword_query_for_slot(slot))
    _append_query(queries, _english_must_include_query(slot.must_include))
    return queries[:_MAX_PEXELS_QUERIES_PER_SLOT]


def _append_query(queries: list[str], query: str | None) -> None:
    if not query:
        return
    normalized = " ".join(query.split()).strip(" ,，。:：;；")
    if not normalized:
        return
    existing = {item.lower() for item in queries}
    if normalized.lower() not in existing:
        queries.append(normalized)


def _simplify_photo_query(query: str) -> str | None:
    words = [
        word.lower()
        for word in _ASCII_WORD_RE.findall(query)
        if word.lower() not in _QUERY_NOISE_WORDS
    ]
    if len(words) >= 2:
        return " ".join(words[:6])
    return None


def _keyword_query_for_slot(slot: VisualSlotPlan) -> str | None:
    text = " ".join(
        [
            slot.paragraph_excerpt,
            slot.visual_intent,
            slot.generation_prompt,
            slot.alt_text,
            slot.caption,
            " ".join(slot.must_include),
        ]
    )
    keywords: list[str] = []
    lowered = text.lower()
    for zh_keyword, english_keyword in _ZH_TO_EN_KEYWORDS:
        if zh_keyword in text:
            _append_query(keywords, english_keyword)
    for token in _ASCII_WORD_RE.findall(lowered):
        if token in _QUERY_NOISE_WORDS:
            continue
        if len(token) >= 3:
            _append_query(keywords, token)
    if "tiger" in keywords and "lion" in keywords:
        return "tiger lion wildlife"
    if keywords:
        return " ".join(keywords[:5])
    return None


def _english_must_include_query(must_include: list[str]) -> str | None:
    words: list[str] = []
    for item in must_include:
        for token in _ASCII_WORD_RE.findall(item):
            if token.lower() not in _QUERY_NOISE_WORDS:
                words.append(token.lower())
    if len(words) >= 2:
        return " ".join(dict.fromkeys(words))
    return None


def _locale_for_query(query: str) -> str:
    ascii_chars = sum(1 for char in query if char.isascii() and char.isalpha())
    non_ascii_chars = sum(1 for char in query if not char.isascii())
    if ascii_chars >= non_ascii_chars:
        return "en-US"
    return "zh-CN"
