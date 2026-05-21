from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.ai.schemas import AssetCandidate, SelectedAssetCandidate, VisualSlotPlan


@dataclass(frozen=True)
class ImageServiceContext:
    run_id: str
    article_id: str
    user_id: str
    target_platform: str
    user_plan: str
    entitlements: set[str]
    quota_snapshot: dict[str, int]
    unlimited_usage: bool = False
    request_id: str | None = None


@dataclass(frozen=True)
class ServiceAvailability:
    available: bool
    reason: str | None = None
    required_entitlement: str | None = None
    required_config: str | None = None


@dataclass(frozen=True)
class ProviderDecision:
    slot_id: str
    selected_provider: str
    fallback_chain: list[str]
    reason: str
    skipped_providers: list[dict[str, Any]]
    cost_tier: str
    risk_level: str


@dataclass(frozen=True)
class GeneratedAssetPayload:
    provider: str
    asset_type: str
    content: bytes
    content_type: str
    extension: str
    source_url: str | None
    author_name: str | None
    author_url: str | None
    metadata: dict[str, Any]


@dataclass(frozen=True)
class StoredAsset:
    storage_url: str
    storage_key: str
    storage_backend: str
    content_type: str
    size_bytes: int
    checksum_sha256: str
    metadata: dict[str, Any]


class ImageSearchService(Protocol):
    provider: str

    async def is_available(self, context: ImageServiceContext) -> ServiceAvailability:
        ...

    async def collect_candidates(
        self,
        *,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
    ) -> list[AssetCandidate]:
        ...

    async def generate_payload(
        self,
        *,
        slot: VisualSlotPlan,
        selected: SelectedAssetCandidate,
        context: ImageServiceContext,
    ) -> GeneratedAssetPayload:
        ...
