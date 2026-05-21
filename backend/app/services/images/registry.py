from __future__ import annotations

import httpx

from app.core.config import Settings
from app.services.images.base import ImageSearchService
from app.services.images.providers import (
    BingMemeImageService,
    GiphyMemeService,
    IconifyIconService,
    ImgflipMemeService,
    LocalMemeTemplateService,
    MermaidDiagramService,
    NanoBananaImageService,
    OpenAIImageGenerationService,
    OpenverseImageSearchService,
    PexelsImageSearchService,
    PixabayImageSearchService,
    SvgConceptDiagramService,
    UnsplashImageSearchService,
)


class UnknownImageProviderError(ValueError):
    pass


class ImageServiceRegistry:
    def __init__(self, services: list[ImageSearchService]) -> None:
        self._services = {service.provider: service for service in services}

    def get(self, provider: str) -> ImageSearchService:
        normalized = _normalize_provider(provider)
        if normalized not in self._services:
            raise UnknownImageProviderError(normalized)
        return self._services[normalized]

    def has(self, provider: str) -> bool:
        return _normalize_provider(provider) in self._services

    def providers(self) -> list[str]:
        return list(self._services)


def build_default_image_service_registry(
    *,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    ai_client: object | None = None,
) -> ImageServiceRegistry:
    return ImageServiceRegistry(
        services=[
            PexelsImageSearchService(settings=settings, http_client=http_client),
            UnsplashImageSearchService(settings=settings, http_client=http_client),
            PixabayImageSearchService(settings=settings, http_client=http_client),
            OpenverseImageSearchService(settings=settings, http_client=http_client),
            NanoBananaImageService(settings=settings, http_client=http_client),
            OpenAIImageGenerationService(settings=settings, http_client=http_client),
            MermaidDiagramService(settings=settings, http_client=http_client),
            IconifyIconService(settings=settings, http_client=http_client),
            LocalMemeTemplateService(settings=settings, http_client=http_client),
            ImgflipMemeService(settings=settings, http_client=http_client),
            GiphyMemeService(settings=settings, http_client=http_client),
            BingMemeImageService(settings=settings, http_client=http_client),
            SvgConceptDiagramService(
                settings=settings,
                http_client=http_client,
                ai_client=ai_client,
            ),
        ]
    )


def _normalize_provider(provider: str) -> str:
    return provider.strip().lower()
