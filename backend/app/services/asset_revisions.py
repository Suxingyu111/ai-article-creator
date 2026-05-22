from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleVersion
from app.models.assets import Asset, AssetRevision
from app.models.enums import ArticleStatus, ArticleVersionStatus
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
        base_version = await self._get_base_version(article, payload.version_id)
        if payload.action == "edit_image" and asset.provider in STOCK_IMAGE_PROVIDERS:
            raise AppError(
                status_code=403,
                code="asset_revision_license_restricted",
                detail="当前图库素材不允许直接进行 AI 二次编辑，请改用重新搜索替换。",
            )
        if payload.action == "move":
            return await self._move_asset(asset, payload)
        if payload.action == "detach":
            return await self._detach_asset(article, base_version, asset, payload)
        provider = _target_provider(payload, asset)
        await self._ensure_revision_allowed(provider=provider, payload=payload, asset=asset)
        return await self._create_replacement(
            article,
            base_version,
            asset,
            payload,
            provider=provider,
        )

    async def _create_replacement(
        self,
        article: Article,
        base_version: ArticleVersion | None,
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
        applied_version = await self._apply_replacement_to_article_version(
            article=article,
            base_version=base_version,
            source_asset=asset,
            new_asset=new_asset,
            payload=payload,
        )
        revision_status = "applied" if applied_version is not None else "ready"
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
                "version_id": applied_version.id if applied_version is not None else None,
                "metadata": revision_metadata,
            },
            status=revision_status,
            usage_json={"provider": provider, "mode": "local_revision_fallback"},
        )
        self.session.add(revision)
        await self.session.commit()
        return AssetRevisionResponse(
            asset_revision_id=revision.id,
            asset_id=new_asset.id,
            article_id=article.id,
            version_id=applied_version.id if applied_version is not None else None,
            status=revision_status,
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
        if payload.action == "edit_image" or provider in AI_IMAGE_REVISION_PROVIDERS:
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
        article: Article,
        base_version: ArticleVersion | None,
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
        applied_version = await self._apply_detach_to_article_version(
            article=article,
            base_version=base_version,
            asset=asset,
            payload=payload,
        )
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
            result_json={
                "asset_id": None,
                "version_id": applied_version.id if applied_version is not None else None,
                "metadata": metadata,
            },
            status="applied",
            usage_json={},
        )
        self.session.add(revision)
        await self.session.commit()
        return AssetRevisionResponse(
            asset_revision_id=revision.id,
            asset_id=None,
            article_id=article.id,
            version_id=applied_version.id if applied_version is not None else None,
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

    async def _get_base_version(
        self,
        article: Article,
        version_id: str | None,
    ) -> ArticleVersion | None:
        resolved_version_id = version_id or article.current_version_id
        if resolved_version_id is None:
            return None
        version = await self.session.get(ArticleVersion, resolved_version_id)
        if version is None or version.article_id != article.id:
            raise AppError(
                status_code=404,
                code="article_version_not_found",
                detail="文章版本不存在或无权访问。",
            )
        return version

    async def _apply_replacement_to_article_version(
        self,
        *,
        article: Article,
        base_version: ArticleVersion | None,
        source_asset: Asset,
        new_asset: Asset,
        payload: AssetRevisionRequest,
    ) -> ArticleVersion | None:
        source_url = source_asset.storage_url
        preview_url = new_asset.storage_url
        if base_version is None or not source_url or not preview_url:
            return None
        content_markdown = base_version.content_markdown or ""
        next_markdown = replace_markdown_asset_url(content_markdown, source_url, preview_url)
        if next_markdown == content_markdown:
            raise AppError(
                status_code=409,
                code="asset_revision_target_missing",
                detail="当前文章版本中没有找到这张素材，请刷新页面后重试。",
            )

        source_metadata = {
            **(source_asset.metadata_json or {}),
            "superseded_by_asset_id": new_asset.id,
            "revision": {
                **_dict_or_empty((source_asset.metadata_json or {}).get("revision")),
                "source_asset_id": source_asset.id,
                "revision_action": payload.action,
                "superseded_by_asset_id": new_asset.id,
            },
        }
        source_asset.metadata_json = source_metadata
        new_asset.metadata_json = {
            **(new_asset.metadata_json or {}),
            "replaces_asset_id": source_asset.id,
        }
        version = await self._create_applied_version(
            article=article,
            base_version=base_version,
            content_markdown=next_markdown,
            action=payload.action,
            source_asset_id=source_asset.id,
            new_asset_id=new_asset.id,
        )
        return version

    async def _apply_detach_to_article_version(
        self,
        *,
        article: Article,
        base_version: ArticleVersion | None,
        asset: Asset,
        payload: AssetRevisionRequest,
    ) -> ArticleVersion | None:
        source_url = asset.storage_url
        if base_version is None or not source_url:
            return None
        content_markdown = base_version.content_markdown or ""
        next_markdown = remove_markdown_asset_block(content_markdown, source_url)
        if next_markdown == content_markdown:
            raise AppError(
                status_code=409,
                code="asset_revision_target_missing",
                detail="当前文章版本中没有找到这张素材，请刷新页面后重试。",
            )

        return await self._create_applied_version(
            article=article,
            base_version=base_version,
            content_markdown=next_markdown,
            action=payload.action,
            source_asset_id=asset.id,
            new_asset_id=None,
        )

    async def _create_applied_version(
        self,
        *,
        article: Article,
        base_version: ArticleVersion,
        content_markdown: str,
        action: str,
        source_asset_id: str,
        new_asset_id: str | None,
    ) -> ArticleVersion:
        result = await self.session.execute(
            select(func.max(ArticleVersion.version_no)).where(
                ArticleVersion.article_id == article.id
            )
        )
        version_no = int(result.scalar_one() or 0) + 1
        content_json = _revision_content_json(
            base_version=base_version,
            content_markdown=content_markdown,
            action=action,
            source_asset_id=source_asset_id,
            new_asset_id=new_asset_id,
        )
        version = ArticleVersion(
            id=new_prefixed_id("version"),
            article_id=article.id,
            version_no=version_no,
            title=base_version.title or article.title,
            outline_json=base_version.outline_json,
            content_json=content_json,
            content_markdown=content_markdown,
            status=ArticleVersionStatus.completed.value,
            created_by=self.current_user.id,
        )
        self.session.add(version)
        await self.session.flush()
        article.current_version_id = version.id
        article.status = ArticleStatus.completed.value
        return version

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


def replace_markdown_asset_url(markdown: str, previous_url: str, next_url: str) -> str:
    if previous_url == next_url:
        return markdown
    return markdown.replace(previous_url, next_url)


def remove_markdown_asset_block(markdown: str, asset_url: str) -> str:
    lines = markdown.splitlines()
    next_lines: list[str] = []
    for index, line in enumerate(lines):
        if not _is_markdown_image_line_for_url(line, asset_url):
            next_lines.append(line)
            continue

        cursor = index + 1
        while cursor < len(lines) and not lines[cursor].strip():
            cursor += 1
        if cursor < len(lines) and _is_caption_line(lines[cursor]):
            cursor += 1
        while next_lines and not next_lines[-1].strip():
            next_lines.pop()
        next_lines.extend(lines[cursor:])
        break
    else:
        return markdown

    return _collapse_markdown_blank_lines("\n".join(next_lines)).strip()


def _is_markdown_image_line_for_url(line: str, asset_url: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("![") or "](" not in stripped or not stripped.endswith(")"):
        return False
    return f"]({asset_url})" in stripped or f"]({asset_url} " in stripped


def _is_caption_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("*") and stripped.endswith("*")


def _collapse_markdown_blank_lines(markdown: str) -> str:
    while "\n\n\n" in markdown:
        markdown = markdown.replace("\n\n\n", "\n\n")
    return markdown


def _dict_or_empty(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _revision_content_json(
    *,
    base_version: ArticleVersion,
    content_markdown: str,
    action: str,
    source_asset_id: str,
    new_asset_id: str | None,
) -> dict[str, Any]:
    content_json = (
        dict(base_version.content_json)
        if isinstance(base_version.content_json, dict)
        else {"type": "markdown"}
    )
    content_json["markdown"] = content_markdown
    revisions = content_json.get("asset_revisions")
    content_json["asset_revisions"] = [
        *(revisions if isinstance(revisions, list) else []),
        {
            "action": action,
            "source_asset_id": source_asset_id,
            "new_asset_id": new_asset_id,
        },
    ]
    return content_json
