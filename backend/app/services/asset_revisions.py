from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleVersion
from app.models.assets import Asset, AssetRevision
from app.models.users import User
from app.schemas.articles import AssetRevisionRequest, AssetRevisionResponse
from app.services.membership import MembershipPolicyService

EDITABLE_IMAGE_PROVIDERS = {"nano_banana", "openai_image", "svg", "mermaid", "iconify"}
STOCK_IMAGE_PROVIDERS = {"pexels", "unsplash", "pixabay", "openverse", "giphy", "imgflip"}
AI_IMAGE_REVISION_PROVIDERS = {"nano_banana", "openai_image"}
STOCK_SEARCH_REVISION_PROVIDERS = {"pexels", "unsplash", "pixabay", "openverse"}
MEME_REVISION_PROVIDERS = {"giphy", "imgflip", "bing_meme", "local_meme_template"}


class AssetRevisionService:
    def __init__(
        self,
        *,
        session: AsyncSession,
        current_user: CurrentUser,
        settings: Settings,
    ) -> None:
        self.session = session
        self.current_user = current_user
        self.settings = settings

    async def revise_asset(
        self,
        asset_id: str,
        payload: AssetRevisionRequest,
    ) -> AssetRevisionResponse:
        asset = await self._get_owned_asset(asset_id)
        article = await self._get_owned_article(payload.article_id)
        if asset.article_id != article.id:
            raise AppError(
                status_code=404,
                code="asset_not_found",
                detail="素材不存在或无权访问。",
            )
        await self._validate_version(article, payload.version_id)
        if payload.action == "edit_image" and asset.provider in STOCK_IMAGE_PROVIDERS:
            raise AppError(
                status_code=403,
                code="asset_revision_license_restricted",
                detail="当前图库素材不允许直接进行 AI 二次编辑，请改用重新搜索替换。",
            )
        if payload.action == "move":
            return await self._move_asset(asset, payload)
        if payload.action == "detach":
            return await self._detach_asset(asset, payload)
        provider = _target_provider(payload, asset)
        await self._ensure_revision_allowed(provider=provider, payload=payload, asset=asset)
        return await self._create_replacement(asset, payload, provider=provider)

    async def _create_replacement(
        self,
        asset: Asset,
        payload: AssetRevisionRequest,
        provider: str,
    ) -> AssetRevisionResponse:
        storage_url = self._write_revision_svg(asset=asset, payload=payload, provider=provider)
        revision_metadata = {
            **(asset.metadata_json or {}),
            "revision": {
                "source_asset_id": asset.id,
                "revision_action": payload.action,
                "revision_instruction": payload.instruction,
                "provider": provider,
            },
            "target_block_id": payload.target_block_id
            or (asset.metadata_json or {}).get("target_block_id"),
            "paragraph_index": payload.paragraph_index
            if payload.paragraph_index is not None
            else (asset.metadata_json or {}).get("paragraph_index"),
            "caption": payload.instruction or (asset.metadata_json or {}).get("caption"),
        }
        new_asset = Asset(
            id=new_prefixed_id("asset"),
            user_id=self.current_user.id,
            article_id=asset.article_id,
            run_id=asset.run_id,
            provider=provider,
            asset_type="svg",
            title=f"{asset.title or '素材'} · 调整版",
            prompt=payload.instruction or asset.prompt,
            source_url=asset.source_url,
            author_name=asset.author_name,
            author_url=asset.author_url,
            storage_url=storage_url,
            metadata_json=revision_metadata,
        )
        self.session.add(new_asset)
        await self.session.flush()
        revision = AssetRevision(
            id=new_prefixed_id("assetrev"),
            user_id=self.current_user.id,
            article_id=asset.article_id or payload.article_id,
            base_version_id=payload.version_id,
            source_asset_id=asset.id,
            new_asset_id=new_asset.id,
            action=payload.action,
            instruction=payload.instruction,
            request_json=payload.model_dump(mode="json"),
            result_json={
                "asset_id": new_asset.id,
                "preview_url": storage_url,
                "metadata": revision_metadata,
            },
            status="ready",
            usage_json={"provider": provider, "mode": "local_revision_fallback"},
        )
        self.session.add(revision)
        await self.session.commit()
        return AssetRevisionResponse(
            asset_revision_id=revision.id,
            asset_id=new_asset.id,
            status="ready",
            preview_url=storage_url,
            caption=_string_or_none(revision_metadata.get("caption")),
            metadata=revision_metadata,
        )

    async def _move_asset(
        self,
        asset: Asset,
        payload: AssetRevisionRequest,
    ) -> AssetRevisionResponse:
        metadata = {
            **(asset.metadata_json or {}),
            "target_block_id": payload.target_block_id
            or (asset.metadata_json or {}).get("target_block_id"),
            "paragraph_index": payload.paragraph_index
            if payload.paragraph_index is not None
            else (asset.metadata_json or {}).get("paragraph_index"),
            "revision": {
                "source_asset_id": asset.id,
                "revision_action": "move",
                "revision_instruction": payload.instruction,
            },
        }
        asset.metadata_json = metadata
        revision = AssetRevision(
            id=new_prefixed_id("assetrev"),
            user_id=self.current_user.id,
            article_id=payload.article_id,
            base_version_id=payload.version_id,
            source_asset_id=asset.id,
            new_asset_id=asset.id,
            action="move",
            instruction=payload.instruction,
            request_json=payload.model_dump(mode="json"),
            result_json={"asset_id": asset.id, "metadata": metadata},
            status="applied",
            usage_json={},
        )
        self.session.add(revision)
        await self.session.commit()
        return AssetRevisionResponse(
            asset_revision_id=revision.id,
            asset_id=asset.id,
            status="applied",
            preview_url=asset.storage_url,
            caption=_string_or_none(metadata.get("caption")),
            metadata=metadata,
        )

    async def _ensure_revision_allowed(
        self,
        *,
        provider: str,
        payload: AssetRevisionRequest,
        asset: Asset,
    ) -> None:
        user = await self._current_user_model()
        membership = MembershipPolicyService(session=self.session, settings=self.settings)
        await membership.ensure_visual_preferences_allowed(user=user, providers=[provider])
        usage_type: str | None = None
        if (
            payload.action in {"regenerate", "edit_image"}
            or provider in AI_IMAGE_REVISION_PROVIDERS
        ):
            await membership.ensure_entitlement_allowed(
                user=user,
                entitlement="ai_image_generation",
                detail="AI 生图和图片编辑为 VIP 权益，请升级会员后使用。",
            )
            usage_type = "ai_image_generation"
        elif provider in STOCK_SEARCH_REVISION_PROVIDERS:
            usage_type = "stock_search"
        elif provider in MEME_REVISION_PROVIDERS:
            usage_type = "meme_search"
        if usage_type is not None:
            await membership.consume_or_record_usage(
                user=user,
                usage_type=usage_type,
                amount=1,
                reason="asset_revision",
                run_id=asset.run_id,
                provider=provider,
                metadata={"asset_id": asset.id, "action": payload.action},
            )

    async def _detach_asset(
        self,
        asset: Asset,
        payload: AssetRevisionRequest,
    ) -> AssetRevisionResponse:
        metadata = {
            **(asset.metadata_json or {}),
            "detached": True,
            "revision": {
                "source_asset_id": asset.id,
                "revision_action": "detach",
                "revision_instruction": payload.instruction,
            },
        }
        asset.metadata_json = metadata
        revision = AssetRevision(
            id=new_prefixed_id("assetrev"),
            user_id=self.current_user.id,
            article_id=payload.article_id,
            base_version_id=payload.version_id,
            source_asset_id=asset.id,
            new_asset_id=None,
            action="detach",
            instruction=payload.instruction,
            request_json=payload.model_dump(mode="json"),
            result_json={"asset_id": None, "metadata": metadata},
            status="applied",
            usage_json={},
        )
        self.session.add(revision)
        await self.session.commit()
        return AssetRevisionResponse(
            asset_revision_id=revision.id,
            asset_id=None,
            status="applied",
            preview_url=None,
            caption=_string_or_none(metadata.get("caption")),
            metadata=metadata,
        )

    async def _get_owned_asset(self, asset_id: str) -> Asset:
        result = await self.session.execute(
            select(Asset).where(Asset.id == asset_id, Asset.user_id == self.current_user.id)
        )
        asset = result.scalar_one_or_none()
        if asset is None:
            raise AppError(
                status_code=404,
                code="asset_not_found",
                detail="素材不存在或无权访问。",
            )
        return asset

    async def _get_owned_article(self, article_id: str) -> Article:
        result = await self.session.execute(
            select(Article).where(Article.id == article_id, Article.user_id == self.current_user.id)
        )
        article = result.scalar_one_or_none()
        if article is None:
            raise AppError(
                status_code=404,
                code="article_not_found",
                detail="文章不存在或无权访问。",
            )
        return article

    async def _current_user_model(self) -> User:
        user = await self.session.get(User, self.current_user.id)
        if user is None:
            raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
        return user

    async def _validate_version(self, article: Article, version_id: str | None) -> None:
        if version_id is None:
            return
        version = await self.session.get(ArticleVersion, version_id)
        if version is None or version.article_id != article.id:
            raise AppError(
                status_code=404,
                code="article_version_not_found",
                detail="文章版本不存在或无权访问。",
            )

    def _write_revision_svg(
        self,
        *,
        asset: Asset,
        payload: AssetRevisionRequest,
        provider: str,
    ) -> str:
        run_segment = asset.run_id or asset.article_id or "manual"
        directory = Path(self.settings.generated_assets_dir) / run_segment
        directory.mkdir(parents=True, exist_ok=True)
        filename = f"{asset.id}_{payload.action}_{new_prefixed_id('rev')}.svg"
        path = directory / filename
        title = _escape_svg(payload.instruction or asset.title or "调整后的文章配图")
        provider_label = _escape_svg(provider)
        path.write_text(
            (
                '<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" '
                'viewBox="0 0 1280 720">'
                '<rect width="1280" height="720" fill="#f8fafc"/>'
                '<rect x="80" y="80" width="1120" height="560" rx="24" fill="#ffffff" '
                'stroke="#2563eb" stroke-width="6"/>'
                '<text x="120" y="190" font-family="Arial, sans-serif" font-size="48" '
                f'fill="#111827">{title[:36]}</text>'
                '<text x="120" y="280" font-family="Arial, sans-serif" font-size="28" '
                f'fill="#475569">revision provider: {provider_label}</text>'
                '<circle cx="1040" cy="430" r="96" fill="#dbeafe"/>'
                '<path d="M990 430h100M1040 380v100" stroke="#2563eb" stroke-width="18" '
                'stroke-linecap="round"/>'
                "</svg>"
            ),
            encoding="utf-8",
        )
        return f"{self.settings.generated_assets_url_path}/{run_segment}/{filename}"


def _target_provider(payload: AssetRevisionRequest, asset: Asset) -> str:
    if payload.provider_preference:
        return payload.provider_preference[0]
    if (
        payload.action in {"regenerate", "edit_image"}
        and asset.provider in EDITABLE_IMAGE_PROVIDERS
    ):
        return asset.provider
    return "svg"


def _escape_svg(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _string_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None
