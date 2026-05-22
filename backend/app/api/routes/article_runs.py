from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import (
    CurrentUser,
    get_current_user,
    get_db_session,
    get_settings_dependency,
    require_csrf,
)
from app.core.config import Settings, get_settings
from app.core.db import AsyncSessionLocal
from app.schemas.agent_execution_logs import AgentExecutionLogResponse
from app.schemas.article_runs import (
    ArticleRunCreate,
    ArticleRunCreated,
    ArticleRunDetail,
    ArticleRunStatusResponse,
    AssetPlanRevisionResponse,
    ResumeAssetPlanRequest,
    ResumeOutlineRequest,
    ResumeTitleRequest,
    ReviseAssetPlanRequest,
)
from app.schemas.events import RunEventRead
from app.services.agent_execution_logs import AgentExecutionLogQueryService
from app.services.article_runs import ArticleRunService
from app.workflows.article_creation.streaming import RunEventStreamService

router = APIRouter()

ArticleRunSessionMaker = async_sessionmaker[AsyncSession]


def get_article_run_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
) -> ArticleRunService:
    return ArticleRunService(session=session, current_user=current_user)


def get_event_stream_sessionmaker() -> ArticleRunSessionMaker:
    return AsyncSessionLocal


@router.post(
    "",
    response_model=ArticleRunCreated,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_article_run(
    payload: ArticleRunCreate,
    background_tasks: BackgroundTasks,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunCreated:
    return await service.create_run(payload, background_tasks=background_tasks)


@router.get("/{run_id}", response_model=ArticleRunDetail)
async def get_article_run(
    run_id: str,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunDetail:
    return await service.get_detail(run_id)


@router.get(
    "/{run_id}/agent-logs",
    response_model=AgentExecutionLogResponse,
    response_model_exclude_none=True,
)
async def list_article_run_agent_logs(
    run_id: str,
    include_payload: bool = Query(default=False),
    status_filter: str | None = Query(default=None, alias="status"),
    agent_name: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
) -> AgentExecutionLogResponse:
    service = AgentExecutionLogQueryService(session=session, current_user=current_user)
    return await service.list_for_run(
        run_id=run_id,
        include_payload=include_payload,
        status=status_filter,
        agent_name=agent_name,
    )


@router.post(
    "/{run_id}/cancel",
    response_model=ArticleRunStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def cancel_article_run(
    run_id: str,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.cancel(run_id)


@router.post(
    "/{run_id}/resume-title",
    response_model=ArticleRunStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def resume_title(
    run_id: str,
    payload: ResumeTitleRequest,
    background_tasks: BackgroundTasks,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.resume_title(run_id, payload, background_tasks=background_tasks)


@router.post(
    "/{run_id}/resume-outline",
    response_model=ArticleRunStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def resume_outline(
    run_id: str,
    payload: ResumeOutlineRequest,
    background_tasks: BackgroundTasks,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.resume_outline(run_id, payload, background_tasks=background_tasks)


@router.post(
    "/{run_id}/resume-asset-plan",
    response_model=ArticleRunStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def resume_asset_plan(
    run_id: str,
    payload: ResumeAssetPlanRequest,
    background_tasks: BackgroundTasks,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.resume_asset_plan(run_id, payload, background_tasks=background_tasks)


@router.post(
    "/{run_id}/asset-plan/revise",
    response_model=AssetPlanRevisionResponse,
    dependencies=[Depends(require_csrf)],
)
async def revise_asset_plan(
    run_id: str,
    payload: ReviseAssetPlanRequest,
    service: ArticleRunService = Depends(get_article_run_service),
) -> AssetPlanRevisionResponse:
    return await service.revise_asset_plan(run_id, payload)


@router.get("/{run_id}/events")
async def stream_article_run_events(
    run_id: str,
    request: Request,
    follow: bool = Query(default=False),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    settings: Settings = Depends(get_settings_dependency),
    sessionmaker: ArticleRunSessionMaker = Depends(get_event_stream_sessionmaker),
) -> StreamingResponse:
    service = RunEventStreamService(settings=settings, sessionmaker=sessionmaker)

    return StreamingResponse(
        service.stream(
            run_id=run_id,
            request=request,
            follow=follow,
            last_event_id=last_event_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def authenticate_event_stream_user(
    request: Request,
    settings: Settings,
    sessionmaker: ArticleRunSessionMaker,
) -> CurrentUser:
    return await RunEventStreamService(
        settings=settings,
        sessionmaker=sessionmaker,
    ).authenticate(request)


async def load_events_snapshot(
    *,
    run_id: str,
    current_user: CurrentUser,
    sessionmaker: ArticleRunSessionMaker,
) -> list[RunEventRead]:
    return await RunEventStreamService(
        settings=get_settings(),
        sessionmaker=sessionmaker,
    ).load_snapshot(run_id=run_id, current_user=current_user)


async def load_follow_events(
    *,
    run_id: str,
    current_user: CurrentUser,
    sequence: int,
    sessionmaker: ArticleRunSessionMaker,
) -> tuple[str, list[RunEventRead]]:
    return await RunEventStreamService(
        settings=get_settings(),
        sessionmaker=sessionmaker,
    ).load_follow_events(run_id=run_id, current_user=current_user, sequence=sequence)
