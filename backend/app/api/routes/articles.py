import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, get_db_session, require_csrf
from app.core.config import Settings, get_settings
from app.models.enums import ArticleStatus
from app.schemas.articles import (
    ArticleAssetRead,
    ArticleAssistantActionCreate,
    ArticleAssistantApplyRequest,
    ArticleAssistantSuggestionRead,
    ArticleDetail,
    ArticleListResponse,
    ArticleStatusResponse,
    ArticleUpdateRequest,
    ArticleVersionCreatedResponse,
    ArticleVersionCreateRequest,
    ArticleVersionRead,
)
from app.services.article_assistant import ArticleAssistantService
from app.services.articles import ArticleService

router = APIRouter()


def get_article_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ArticleService:
    return ArticleService(session=session, current_user=current_user, settings=settings)


def get_article_assistant_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> ArticleAssistantService:
    return ArticleAssistantService(session=session, current_user=current_user, settings=settings)


@router.get("", response_model=ArticleListResponse)
async def list_articles(
    status: ArticleStatus | None = None,
    keyword: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    service: ArticleService = Depends(get_article_service),
) -> ArticleListResponse:
    return await service.list_articles(
        status=status,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.get("/{article_id}", response_model=ArticleDetail)
async def get_article(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> ArticleDetail:
    return await service.get_detail(article_id)


@router.get("/{article_id}/versions", response_model=list[ArticleVersionRead])
async def list_article_versions(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> list[ArticleVersionRead]:
    return await service.list_versions(article_id)


@router.post(
    "/{article_id}/versions",
    response_model=ArticleVersionCreatedResponse,
    dependencies=[Depends(require_csrf)],
)
async def create_article_version(
    article_id: str,
    payload: ArticleVersionCreateRequest,
    service: ArticleService = Depends(get_article_service),
) -> ArticleVersionCreatedResponse:
    return await service.create_version(article_id, payload)


@router.get("/{article_id}/assets", response_model=list[ArticleAssetRead])
async def list_article_assets(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> list[ArticleAssetRead]:
    return await service.list_assets(article_id)


@router.get("/{article_id}/asset-package")
async def download_article_asset_package(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> Response:
    package = await service.build_asset_package(article_id)
    return Response(
        content=package.content,
        media_type="application/zip",
        headers={"Content-Disposition": _attachment_content_disposition(package.filename)},
    )


@router.post(
    "/{article_id}/assistant-actions",
    response_model=ArticleAssistantSuggestionRead,
    dependencies=[Depends(require_csrf)],
)
async def create_article_assistant_action(
    article_id: str,
    payload: ArticleAssistantActionCreate,
    service: ArticleAssistantService = Depends(get_article_assistant_service),
) -> ArticleAssistantSuggestionRead:
    return await service.create_suggestion(article_id, payload)


@router.get(
    "/{article_id}/assistant-actions/{suggestion_id}",
    response_model=ArticleAssistantSuggestionRead,
)
async def get_article_assistant_action(
    article_id: str,
    suggestion_id: str,
    service: ArticleAssistantService = Depends(get_article_assistant_service),
) -> ArticleAssistantSuggestionRead:
    return await service.get_suggestion(article_id, suggestion_id)


@router.post(
    "/{article_id}/assistant-actions/{suggestion_id}/apply",
    response_model=ArticleVersionCreatedResponse,
    dependencies=[Depends(require_csrf)],
)
async def apply_article_assistant_action(
    article_id: str,
    suggestion_id: str,
    payload: ArticleAssistantApplyRequest,
    service: ArticleAssistantService = Depends(get_article_assistant_service),
) -> ArticleVersionCreatedResponse:
    return await service.apply_suggestion(article_id, suggestion_id, payload)


@router.post(
    "/{article_id}/assistant-actions/{suggestion_id}/reject",
    response_model=ArticleAssistantSuggestionRead,
    dependencies=[Depends(require_csrf)],
)
async def reject_article_assistant_action(
    article_id: str,
    suggestion_id: str,
    service: ArticleAssistantService = Depends(get_article_assistant_service),
) -> ArticleAssistantSuggestionRead:
    return await service.reject_suggestion(article_id, suggestion_id)


@router.patch(
    "/{article_id}",
    response_model=ArticleDetail,
    dependencies=[Depends(require_csrf)],
)
async def update_article(
    article_id: str,
    payload: ArticleUpdateRequest,
    service: ArticleService = Depends(get_article_service),
) -> ArticleDetail:
    return await service.update_article(article_id, payload)


@router.post(
    "/{article_id}/archive",
    response_model=ArticleStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def archive_article(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> ArticleStatusResponse:
    return await service.archive(article_id)


def _attachment_content_disposition(filename: str) -> str:
    ascii_fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("._")
    if not ascii_fallback:
        ascii_fallback = "article-assets.zip"
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{quote(filename)}'
