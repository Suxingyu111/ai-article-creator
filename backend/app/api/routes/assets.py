from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    get_current_user,
    get_db_session,
    get_settings_dependency,
    require_csrf,
)
from app.core.config import Settings
from app.schemas.articles import AssetRevisionRequest, AssetRevisionResponse
from app.services.asset_revisions import AssetRevisionService

router = APIRouter()


def get_asset_revision_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dependency),
) -> AssetRevisionService:
    return AssetRevisionService(
        session=session,
        current_user=current_user,
        settings=settings,
    )


@router.post(
    "/{asset_id}/revise",
    response_model=AssetRevisionResponse,
    dependencies=[Depends(require_csrf)],
)
async def revise_asset(
    asset_id: str,
    payload: AssetRevisionRequest,
    service: AssetRevisionService = Depends(get_asset_revision_service),
) -> AssetRevisionResponse:
    return await service.revise_asset(asset_id, payload)


@router.post(
    "/{asset_id}/move",
    response_model=AssetRevisionResponse,
    dependencies=[Depends(require_csrf)],
)
async def move_asset(
    asset_id: str,
    payload: AssetRevisionRequest,
    service: AssetRevisionService = Depends(get_asset_revision_service),
) -> AssetRevisionResponse:
    return await service.revise_asset(asset_id, payload.model_copy(update={"action": "move"}))


@router.post(
    "/{asset_id}/detach",
    response_model=AssetRevisionResponse,
    dependencies=[Depends(require_csrf)],
)
async def detach_asset(
    asset_id: str,
    payload: AssetRevisionRequest,
    service: AssetRevisionService = Depends(get_asset_revision_service),
) -> AssetRevisionResponse:
    return await service.revise_asset(asset_id, payload.model_copy(update={"action": "detach"}))
