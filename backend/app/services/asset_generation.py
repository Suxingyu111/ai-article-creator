from __future__ import annotations

import html
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.schemas import AssetSlot
from app.core.config import Settings

_SAFE_PATH_PART_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_MAX_IMAGE_BYTES = 8 * 1024 * 1024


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
        if slot.provider == "pexels" and self.settings.pexels_api_key:
            try:
                return await self._generate_pexels_asset(run_id=run_id, slot=slot)
            except Exception as exc:
                return self._generate_svg_asset(
                    run_id=run_id,
                    slot=slot,
                    fallback_reason=type(exc).__name__,
                )
        return self._generate_svg_asset(run_id=run_id, slot=slot)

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

    def _generate_svg_asset(
        self,
        *,
        run_id: str,
        slot: AssetSlot,
        fallback_reason: str | None = None,
    ) -> GeneratedAsset:
        storage_url, file_path = self._local_asset_path(
            run_id=run_id,
            slot_id=slot.id,
            extension=".svg",
        )
        file_path.write_text(_render_concept_svg(slot), encoding="utf-8")
        metadata = {
            "slot_id": slot.id,
            "section_id": slot.section_id,
            "alt_text": slot.alt_text,
            "caption": slot.caption,
            "persistence_status": "local_generated_svg",
            "candidate_count": 1,
            "fallback_from_provider": slot.provider if slot.provider != "svg" else None,
        }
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
    intent = _escape_svg_text(slot.intent)
    query = _escape_svg_text(slot.query)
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
