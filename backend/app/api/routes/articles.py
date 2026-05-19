from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, get_db_session, require_csrf
from app.models.enums import ArticleStatus
from app.schemas.articles import (
    ArticleAssetRead,
    ArticleDetail,
    ArticleListResponse,
    ArticleStatusResponse,
    ArticleUpdateRequest,
    ArticleVersionRead,
)
from app.services.articles import ArticleService

router = APIRouter()


def get_article_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
) -> ArticleService:
    return ArticleService(session=session, current_user=current_user)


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


@router.get("/{article_id}/assets", response_model=list[ArticleAssetRead])
async def list_article_assets(
    article_id: str,
    service: ArticleService = Depends(get_article_service),
) -> list[ArticleAssetRead]:
    return await service.list_assets(article_id)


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
