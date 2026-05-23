from __future__ import annotations

import io
import mimetypes
import posixpath
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus
from app.schemas.articles import (
    ArticleAssetRead,
    ArticleDetail,
    ArticleListItem,
    ArticleListResponse,
    ArticleStatusResponse,
    ArticleUpdateRequest,
    ArticleVersionCreatedResponse,
    ArticleVersionCreateRequest,
    ArticleVersionRead,
)
from app.services.images.storage import resolve_generated_assets_dir

IMAGE_PACKAGE_EXTENSIONS = {
    ".apng",
    ".avif",
    ".gif",
    ".jpeg",
    ".jpg",
    ".png",
    ".svg",
    ".webp",
}
UNSAFE_ZIP_NAME_PATTERN = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


@dataclass(frozen=True)
class ArticleAssetPackage:
    content: bytes
    filename: str


@dataclass(frozen=True)
class LatestRunSummary:
    id: str
    status: RunStatus


class ArticleService:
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
        else:
            filters.append(Article.status != ArticleStatus.archived.value)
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
        items: list[ArticleListItem] = []
        for article in articles:
            latest_run = await self._latest_run_summary(article.id)
            display = article_display_state(
                article_status=ArticleStatus(article.status),
                latest_run_status=latest_run.status if latest_run else None,
            )
            items.append(
                ArticleListItem(
                    id=article.id,
                    title=article.title,
                    topic=article.topic,
                    status=ArticleStatus(article.status),
                    current_version_id=article.current_version_id,
                    latest_run_id=latest_run.id if latest_run else None,
                    latest_run_status=latest_run.status if latest_run else None,
                    display_status=display["display_status"],
                    progress_percent=display["progress_percent"],
                    action_kind=display["action_kind"],
                    asset_count=await self._asset_count(article.id),
                    updated_at=article.updated_at,
                )
            )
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
        latest_run = await self._latest_run_summary(article.id)
        return ArticleDetail(
            id=article.id,
            title=article.title,
            topic=article.topic,
            status=ArticleStatus(article.status),
            current_version_id=article.current_version_id,
            current_version=current_version,
            latest_run_id=latest_run.id if latest_run else None,
            latest_run_status=latest_run.status if latest_run else None,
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

    async def create_version(
        self,
        article_id: str,
        payload: ArticleVersionCreateRequest,
    ) -> ArticleVersionCreatedResponse:
        article = await self._get_owned_article(article_id)
        if article.current_version_id != payload.base_version_id:
            raise AppError(
                status_code=409,
                code="version_conflict",
                detail="当前文章已存在更新版本，请刷新后再保存。",
                extra={"current_version_id": article.current_version_id},
            )

        base_version = await self.session.get(ArticleVersion, payload.base_version_id)
        if base_version is None or base_version.article_id != article.id:
            raise AppError(
                status_code=404,
                code="article_version_not_found",
                detail="文章版本不存在或无权访问。",
            )

        version_no = await self._next_version_no(article.id)
        title = payload.title or article.title
        version = ArticleVersion(
            id=new_prefixed_id("version"),
            article_id=article.id,
            version_no=version_no,
            title=title,
            outline_json=base_version.outline_json,
            content_json=payload.content_json
            or {
                "type": "markdown",
                "markdown": payload.content_markdown,
                "save_reason": payload.save_reason,
            },
            content_markdown=payload.content_markdown,
            status=ArticleVersionStatus.completed.value,
            created_by=self.current_user.id,
        )
        self.session.add(version)
        await self.session.flush()
        if payload.title is not None:
            article.title = payload.title
        article.current_version_id = version.id
        article.status = ArticleStatus.completed.value
        await self.session.commit()
        return ArticleVersionCreatedResponse(
            article_id=article.id,
            version_id=version.id,
            version_no=version.version_no,
            status=ArticleVersionStatus(version.status),
        )

    async def list_assets(self, article_id: str) -> list[ArticleAssetRead]:
        article = await self._get_owned_article(article_id)
        result = await self.session.execute(
            select(Asset)
            .where(Asset.article_id == article.id, Asset.user_id == self.current_user.id)
            .order_by(Asset.created_at.desc())
        )
        return [serialize_asset(asset) for asset in result.scalars() if _is_active_asset(asset)]

    async def build_asset_package(self, article_id: str) -> ArticleAssetPackage:
        article = await self._get_owned_article(article_id)
        result = await self.session.execute(
            select(Asset)
            .where(Asset.article_id == article.id, Asset.user_id == self.current_user.id)
            .order_by(Asset.created_at.asc(), Asset.id.asc())
        )
        assets = [
            asset
            for asset in result.scalars()
            if _is_active_asset(asset) and asset.storage_url
        ]
        assets.sort(key=_asset_package_sort_key)
        if not assets:
            raise AppError(
                status_code=404,
                code="asset_package_empty",
                detail="当前文章暂无可下载素材。",
            )

        buffer = io.BytesIO()
        used_names: set[str] = set()
        with zipfile.ZipFile(buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
            for index, asset in enumerate(assets, start=1):
                content, content_type = await self._load_asset_content(asset)
                entry_name = _unique_asset_entry_name(
                    asset=asset,
                    index=index,
                    content_type=content_type,
                    used_names=used_names,
                )
                archive.writestr(entry_name, content)

        return ArticleAssetPackage(
            content=buffer.getvalue(),
            filename=f"{_safe_zip_name(article.title or article.topic or article.id)}-素材包.zip",
        )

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

    async def _latest_run_summary(self, article_id: str) -> LatestRunSummary | None:
        result = await self.session.execute(
            select(ArticleRun.id, ArticleRun.status)
            .where(ArticleRun.article_id == article_id, ArticleRun.user_id == self.current_user.id)
            .order_by(ArticleRun.created_at.desc())
            .limit(1)
        )
        row = result.one_or_none()
        if row is None:
            return None
        return LatestRunSummary(id=row.id, status=RunStatus(row.status))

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

    async def _next_version_no(self, article_id: str) -> int:
        result = await self.session.execute(
            select(func.max(ArticleVersion.version_no)).where(
                ArticleVersion.article_id == article_id
            )
        )
        return int(result.scalar_one_or_none() or 0) + 1

    async def _load_asset_content(self, asset: Asset) -> tuple[bytes, str | None]:
        storage_url = asset.storage_url
        if not storage_url:
            raise AppError(
                status_code=404,
                code="asset_package_asset_missing",
                detail="素材文件不存在，请重新生成素材后再下载。",
                extra={"asset_id": asset.id},
            )

        parsed = urlparse(storage_url)
        if _is_generated_asset_path(parsed.path if parsed.scheme else storage_url, self.settings):
            file_path = _local_generated_asset_path(storage_url, self.settings)
            if not file_path.is_file():
                raise AppError(
                    status_code=404,
                    code="asset_package_asset_missing",
                    detail="素材文件不存在，请重新生成素材后再下载。",
                    extra={"asset_id": asset.id},
                )
            return file_path.read_bytes(), mimetypes.guess_type(file_path.name)[0]

        if parsed.scheme in {"http", "https"}:
            return await self._download_remote_asset(asset)

        raise AppError(
            status_code=422,
            code="asset_package_unsupported_url",
            detail="素材文件地址暂不支持打包下载。",
            extra={"asset_id": asset.id},
        )

    async def _download_remote_asset(self, asset: Asset) -> tuple[bytes, str | None]:
        assert asset.storage_url is not None
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.asset_download_timeout_seconds,
                follow_redirects=True,
            ) as client:
                response = await client.get(asset.storage_url)
        except httpx.HTTPError as exc:
            raise AppError(
                status_code=502,
                code="asset_package_download_failed",
                detail="素材图片下载失败，请稍后重试。",
                extra={"asset_id": asset.id},
            ) from exc

        if response.status_code >= 400:
            raise AppError(
                status_code=502,
                code="asset_package_download_failed",
                detail="素材图片下载失败，请稍后重试。",
                extra={"asset_id": asset.id, "upstream_status": response.status_code},
            )

        content_type = _response_content_type(response)
        if content_type and not (
            content_type.startswith("image/")
            or content_type in {"application/octet-stream", "binary/octet-stream"}
        ):
            raise AppError(
                status_code=502,
                code="asset_package_download_failed",
                detail="素材地址返回的不是图片内容，请重新生成素材后再下载。",
                extra={"asset_id": asset.id},
            )
        if not response.content:
            raise AppError(
                status_code=502,
                code="asset_package_download_failed",
                detail="素材图片下载失败，请稍后重试。",
                extra={"asset_id": asset.id},
            )
        return response.content, content_type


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


def article_display_state(
    *,
    article_status: ArticleStatus,
    latest_run_status: RunStatus | None,
) -> dict[str, Any]:
    if article_status == ArticleStatus.archived:
        return {
            "display_status": "已删除",
            "progress_percent": None,
            "action_kind": "view_cancelled",
        }
    if latest_run_status == RunStatus.waiting_title:
        return {
            "display_status": "待选标题",
            "progress_percent": 10,
            "action_kind": "continue_title",
        }
    if latest_run_status == RunStatus.waiting_outline:
        return {
            "display_status": "待定大纲",
            "progress_percent": 25,
            "action_kind": "continue_outline",
        }
    if latest_run_status == RunStatus.created:
        return {
            "display_status": "待开始",
            "progress_percent": 5,
            "action_kind": "view_progress",
        }
    if latest_run_status == RunStatus.running:
        return {
            "display_status": "正在准备",
            "progress_percent": 35,
            "action_kind": "view_progress",
        }
    if latest_run_status == RunStatus.generating_body:
        return {
            "display_status": "正文生成中",
            "progress_percent": 55,
            "action_kind": "view_progress",
        }
    if latest_run_status == RunStatus.waiting_asset_plan:
        return {
            "display_status": "待审配图",
            "progress_percent": 70,
            "action_kind": "view_progress",
        }
    if latest_run_status == RunStatus.generating_assets:
        return {
            "display_status": "配图生成中",
            "progress_percent": 80,
            "action_kind": "view_progress",
        }
    if latest_run_status == RunStatus.failed:
        return {
            "display_status": "生成失败",
            "progress_percent": None,
            "action_kind": "view_failed",
        }
    if latest_run_status == RunStatus.cancelled:
        return {
            "display_status": "已取消",
            "progress_percent": None,
            "action_kind": "view_cancelled",
        }
    if article_status == ArticleStatus.completed or latest_run_status == RunStatus.completed:
        return {
            "display_status": "已完成",
            "progress_percent": 100,
            "action_kind": "edit",
        }
    if article_status == ArticleStatus.generating:
        return {
            "display_status": "正在创作",
            "progress_percent": 35,
            "action_kind": "view_progress",
        }
    return {
        "display_status": "草稿",
        "progress_percent": None,
        "action_kind": "edit",
    }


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


def _is_active_asset(asset: Asset) -> bool:
    metadata = asset.metadata_json or {}
    if metadata.get("detached") is True:
        return False
    if isinstance(metadata.get("superseded_by_asset_id"), str):
        return False
    revision = metadata.get("revision")
    return not (
        isinstance(revision, dict)
        and isinstance(revision.get("superseded_by_asset_id"), str)
    )


def _asset_package_sort_key(asset: Asset) -> tuple[int, str, object, str]:
    metadata = asset.metadata_json or {}
    paragraph_index = _int_or_none(metadata.get("paragraph_index"))
    target_block_id = _string_or_none(metadata.get("target_block_id")) or ""
    return (
        paragraph_index if paragraph_index is not None else 10_000,
        target_block_id,
        asset.created_at,
        asset.id,
    )


def _is_generated_asset_path(storage_path: str, settings: Settings) -> bool:
    path = _url_path_without_query(storage_path)
    url_path = "/" + settings.generated_assets_url_path.strip("/")
    if url_path == "/":
        return path.startswith("/")
    return path == url_path or path.startswith(f"{url_path}/")


def _local_generated_asset_path(storage_url: str, settings: Settings) -> Path:
    parsed = urlparse(storage_url)
    path = _url_path_without_query(parsed.path if parsed.scheme else storage_url)
    url_path = "/" + settings.generated_assets_url_path.strip("/")
    if url_path != "/":
        relative_path = path.removeprefix(url_path).lstrip("/")
    else:
        relative_path = path.lstrip("/")
    normalized = posixpath.normpath(unquote(relative_path))
    if normalized in {"", "."} or normalized == ".." or normalized.startswith("../"):
        raise AppError(
            status_code=422,
            code="asset_package_unsupported_url",
            detail="素材文件地址暂不支持打包下载。",
        )

    base_dir = resolve_generated_assets_dir(settings).resolve()
    file_path = (base_dir / Path(*normalized.split("/"))).resolve()
    if file_path != base_dir and base_dir not in file_path.parents:
        raise AppError(
            status_code=422,
            code="asset_package_unsupported_url",
            detail="素材文件地址暂不支持打包下载。",
        )
    return file_path


def _url_path_without_query(value: str) -> str:
    return value.split("?", 1)[0].split("#", 1)[0]


def _response_content_type(response: httpx.Response) -> str | None:
    content_type = response.headers.get("Content-Type")
    if not content_type:
        return None
    return content_type.split(";", 1)[0].strip().lower() or None


def _unique_asset_entry_name(
    *,
    asset: Asset,
    index: int,
    content_type: str | None,
    used_names: set[str],
) -> str:
    title = asset.title or _string_or_none((asset.metadata_json or {}).get("caption")) or asset.id
    stem = _safe_zip_name(title)
    extension = _asset_extension(asset, content_type)
    entry_name = f"images/{index:02d}-{stem}{extension}"
    if entry_name not in used_names:
        used_names.add(entry_name)
        return entry_name

    suffix = _safe_zip_name(asset.id)[-8:]
    deduped_name = f"images/{index:02d}-{stem}-{suffix}{extension}"
    counter = 2
    while deduped_name in used_names:
        deduped_name = f"images/{index:02d}-{stem}-{suffix}-{counter}{extension}"
        counter += 1
    used_names.add(deduped_name)
    return deduped_name


def _asset_extension(asset: Asset, content_type: str | None) -> str:
    if asset.storage_url:
        path = unquote(urlparse(asset.storage_url).path)
        suffix = Path(path).suffix.lower()
        if suffix in IMAGE_PACKAGE_EXTENSIONS:
            return ".jpg" if suffix == ".jpeg" else suffix
    if content_type:
        extension = mimetypes.guess_extension(content_type)
        if extension:
            return ".jpg" if extension in {".jpe", ".jpeg"} else extension
    if asset.asset_type == "svg":
        return ".svg"
    return ".bin"


def _safe_zip_name(value: str) -> str:
    compact = re.sub(r"\s+", " ", value).strip()
    safe = UNSAFE_ZIP_NAME_PATTERN.sub("_", compact).strip(" ._")
    return safe[:80] or "asset"
