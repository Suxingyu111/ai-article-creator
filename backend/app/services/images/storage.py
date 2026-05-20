from __future__ import annotations

import hashlib
from pathlib import Path

from app.ai.schemas import VisualSlotPlan
from app.core.config import Settings
from app.services.images.base import GeneratedAssetPayload, ImageServiceContext, StoredAsset


class LocalAssetStorageService:
    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings

    async def store_payload(
        self,
        *,
        payload: GeneratedAssetPayload,
        context: ImageServiceContext,
        slot: VisualSlotPlan,
        asset_id: str,
    ) -> StoredAsset:
        safe_run_id = _safe_path_part(context.run_id)
        safe_slot_id = _safe_path_part(slot.slot_id)
        safe_provider = _safe_path_part(payload.provider)
        assets_dir = resolve_generated_assets_dir(self.settings)
        run_dir = assets_dir / safe_run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{safe_slot_id}-{safe_provider}-{_safe_path_part(asset_id)}{payload.extension}"
        file_path = run_dir / file_name
        file_path.write_bytes(payload.content)
        url_path = self.settings.generated_assets_url_path.rstrip("/")
        storage_url = f"{url_path}/{safe_run_id}/{file_name}"
        checksum = hashlib.sha256(payload.content).hexdigest()
        return StoredAsset(
            storage_url=storage_url,
            storage_key=f"{safe_run_id}/{file_name}",
            storage_backend="local",
            content_type=payload.content_type,
            size_bytes=len(payload.content),
            checksum_sha256=checksum,
            metadata={
                "backend": "local",
                "key": f"{safe_run_id}/{file_name}",
                "content_type": payload.content_type,
                "size_bytes": len(payload.content),
                "checksum_sha256": checksum,
            },
        )


class TencentCosAssetStorageService:
    def __init__(self, *, settings: Settings) -> None:
        self.settings = settings

    async def store_payload(
        self,
        *,
        payload: GeneratedAssetPayload,
        context: ImageServiceContext,
        slot: VisualSlotPlan,
        asset_id: str,
    ) -> StoredAsset:
        if not all(
            [
                self.settings.cos_secret_id,
                self.settings.cos_secret_key,
                self.settings.cos_region,
                self.settings.cos_bucket,
            ]
        ):
            raise ValueError("cos_not_configured")
        try:
            from qcloud_cos import CosConfig, CosS3Client
        except ImportError as exc:
            raise ValueError("qcloud_cos_not_installed") from exc

        key = _cos_key(
            settings=self.settings,
            context=context,
            slot=slot,
            provider=payload.provider,
            asset_id=asset_id,
            extension=payload.extension,
        )
        config = CosConfig(
            Region=self.settings.cos_region,
            SecretId=self.settings.cos_secret_id,
            SecretKey=self.settings.cos_secret_key,
            Scheme="https",
            Timeout=self.settings.asset_download_timeout_seconds,
        )
        client = CosS3Client(config)
        client.put_object(
            Bucket=self.settings.cos_bucket,
            Body=payload.content,
            Key=key,
            StorageClass="STANDARD",
            ContentType=payload.content_type,
            CacheControl="public, max-age=31536000, immutable",
        )
        storage_url = _cos_public_url(settings=self.settings, key=key)
        checksum = hashlib.sha256(payload.content).hexdigest()
        return StoredAsset(
            storage_url=storage_url,
            storage_key=key,
            storage_backend="tencent_cos",
            content_type=payload.content_type,
            size_bytes=len(payload.content),
            checksum_sha256=checksum,
            metadata={
                "backend": "tencent_cos",
                "bucket": self.settings.cos_bucket,
                "region": self.settings.cos_region,
                "key": key,
                "url": storage_url,
                "content_type": payload.content_type,
                "size_bytes": len(payload.content),
                "checksum_sha256": checksum,
            },
        )


def build_asset_storage_service(
    settings: Settings,
) -> LocalAssetStorageService | TencentCosAssetStorageService:
    if settings.asset_storage_backend == "tencent_cos":
        return TencentCosAssetStorageService(settings=settings)
    return LocalAssetStorageService(settings=settings)


def resolve_generated_assets_dir(settings: Settings) -> Path:
    assets_dir = Path(settings.generated_assets_dir)
    if assets_dir.is_absolute():
        return assets_dir
    return Path.cwd() / assets_dir


def _cos_key(
    *,
    settings: Settings,
    context: ImageServiceContext,
    slot: VisualSlotPlan,
    provider: str,
    asset_id: str,
    extension: str,
) -> str:
    prefix = settings.cos_asset_prefix.strip("/")
    return "/".join(
        [
            prefix,
            "users",
            _safe_path_part(context.user_id),
            "articles",
            _safe_path_part(context.article_id),
            "runs",
            _safe_path_part(context.run_id),
            "slots",
            _safe_path_part(slot.slot_id),
            f"{_safe_path_part(provider)}-{_safe_path_part(asset_id)}{extension}",
        ]
    )


def _cos_public_url(*, settings: Settings, key: str) -> str:
    if settings.cos_public_base_url:
        return f"{settings.cos_public_base_url.rstrip('/')}/{key}"
    assert settings.cos_bucket is not None
    assert settings.cos_region is not None
    return f"https://{settings.cos_bucket}.cos.{settings.cos_region}.myqcloud.com/{key}"


def _safe_path_part(value: str) -> str:
    safe = "".join(char if char.isalnum() or char in {"-", "_"} else "_" for char in value)
    return safe.strip("_") or "asset"
