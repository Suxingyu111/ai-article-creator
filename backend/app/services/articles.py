from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.errors import AppError
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.enums import ArticleStatus, ArticleVersionStatus
from app.schemas.articles import (
    ArticleAssetRead,
    ArticleDetail,
    ArticleListItem,
    ArticleListResponse,
    ArticleStatusResponse,
    ArticleUpdateRequest,
    ArticleVersionRead,
)


class ArticleService:
    def __init__(self, *, session: AsyncSession, current_user: CurrentUser) -> None:
        self.session = session
        self.current_user = current_user

    async def list_articles(
        self,
        *,
        status: ArticleStatus | None,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> ArticleListResponse:
        filters = [Article.user_id == self.current_user.id]
        if status is not None:
            filters.append(Article.status == status.value)
        if keyword:
            like_keyword = f"%{keyword}%"
            filters.append(or_(Article.title.like(like_keyword), Article.topic.like(like_keyword)))
        total = int(
            (
                await self.session.execute(
                    select(func.count(Article.id)).where(*filters)
                )
            ).scalar_one()
        )
        result = await self.session.execute(
            select(Article)
            .where(*filters)
            .order_by(Article.updated_at.desc(), Article.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        articles = list(result.scalars())
        items = [
            ArticleListItem(
                id=article.id,
                title=article.title,
                topic=article.topic,
                status=ArticleStatus(article.status),
                current_version_id=article.current_version_id,
                latest_run_id=await self._latest_run_id(article.id),
                asset_count=await self._asset_count(article.id),
                updated_at=article.updated_at,
            )
            for article in articles
        ]
        return ArticleListResponse(items=items, total=total, page=page, page_size=page_size)

    async def get_detail(self, article_id: str) -> ArticleDetail:
        article = await self._get_owned_article(article_id)
        current_version = None
        if article.current_version_id:
            version = await self.session.get(ArticleVersion, article.current_version_id)
            if version is not None and version.article_id == article.id:
                current_version = serialize_version(version)
        asset_count = int(
            (
                await self.session.execute(
                    select(func.count(Asset.id)).where(
                        Asset.article_id == article.id,
                        Asset.user_id == self.current_user.id,
                    )
                )
            ).scalar_one()
        )
        return ArticleDetail(
            id=article.id,
            title=article.title,
            topic=article.topic,
            status=ArticleStatus(article.status),
            current_version_id=article.current_version_id,
            current_version=current_version,
            latest_run_id=await self._latest_run_id(article.id),
            asset_count=asset_count,
            created_at=article.created_at,
            updated_at=article.updated_at,
        )

    async def list_versions(self, article_id: str) -> list[ArticleVersionRead]:
        article = await self._get_owned_article(article_id)
        result = await self.session.execute(
            select(ArticleVersion)
            .where(ArticleVersion.article_id == article.id)
            .order_by(ArticleVersion.version_no.desc())
        )
        return [serialize_version(version) for version in result.scalars()]

    async def list_assets(self, article_id: str) -> list[ArticleAssetRead]:
        article = await self._get_owned_article(article_id)
        result = await self.session.execute(
            select(Asset)
            .where(Asset.article_id == article.id, Asset.user_id == self.current_user.id)
            .order_by(Asset.created_at.desc())
        )
        return [serialize_asset(asset) for asset in result.scalars()]

    async def update_article(
        self,
        article_id: str,
        payload: ArticleUpdateRequest,
    ) -> ArticleDetail:
        article = await self._get_owned_article(article_id)
        if payload.title is not None:
            article.title = payload.title
        await self.session.commit()
        return await self.get_detail(article_id)

    async def archive(self, article_id: str) -> ArticleStatusResponse:
        article = await self._get_owned_article(article_id)
        article.status = ArticleStatus.archived.value
        await self.session.commit()
        return ArticleStatusResponse(id=article.id, status=ArticleStatus(article.status))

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

    async def _latest_run_id(self, article_id: str) -> str | None:
        result = await self.session.execute(
            select(ArticleRun.id)
            .where(ArticleRun.article_id == article_id, ArticleRun.user_id == self.current_user.id)
            .order_by(ArticleRun.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _asset_count(self, article_id: str) -> int:
        return int(
            (
                await self.session.execute(
                    select(func.count(Asset.id)).where(
                        Asset.article_id == article_id,
                        Asset.user_id == self.current_user.id,
                    )
                )
            ).scalar_one()
        )


def serialize_version(version: ArticleVersion) -> ArticleVersionRead:
    return ArticleVersionRead(
        id=version.id,
        article_id=version.article_id,
        version_no=version.version_no,
        title=version.title,
        outline=version.outline_json,
        content_json=version.content_json,
        content_markdown=version.content_markdown,
        status=ArticleVersionStatus(version.status),
        created_by=version.created_by,
        created_at=version.created_at,
    )


def serialize_asset(asset: Asset) -> ArticleAssetRead:
    metadata = asset.metadata_json or {}
    return ArticleAssetRead(
        id=asset.id,
        article_id=asset.article_id,
        run_id=asset.run_id,
        provider=asset.provider,
        asset_type=asset.asset_type,
        title=asset.title,
        prompt=asset.prompt,
        source_url=asset.source_url,
        storage_url=asset.storage_url,
        section_id=_string_or_none(metadata.get("section_id")),
        target_block_id=_string_or_none(metadata.get("target_block_id")),
        paragraph_index=_int_or_none(metadata.get("paragraph_index")),
        placement_kind=_string_or_none(metadata.get("placement_kind")),
        match_score=_int_or_none(metadata.get("match_score")),
        selected_reason=_string_or_none(metadata.get("selected_reason")),
        metadata=metadata,
        created_at=asset.created_at,
    )


def _string_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) else None
