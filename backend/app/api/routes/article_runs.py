import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_current_user, get_db_session, require_csrf
from app.schemas.article_runs import (
    ArticleRunCreate,
    ArticleRunCreated,
    ArticleRunDetail,
    ArticleRunStatusResponse,
    ResumeOutlineRequest,
    ResumeTitleRequest,
)
from app.schemas.events import RunEventRead
from app.services.article_runs import ArticleRunService

router = APIRouter()


def get_article_run_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(get_current_user),
) -> ArticleRunService:
    return ArticleRunService(session=session, current_user=current_user)


@router.post(
    "",
    response_model=ArticleRunCreated,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
async def create_article_run(
    payload: ArticleRunCreate,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunCreated:
    return await service.create_run(payload)


@router.get("/{run_id}", response_model=ArticleRunDetail)
async def get_article_run(
    run_id: str,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunDetail:
    return await service.get_detail(run_id)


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
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.resume_title(run_id, payload)


@router.post(
    "/{run_id}/resume-outline",
    response_model=ArticleRunStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def resume_outline(
    run_id: str,
    payload: ResumeOutlineRequest,
    service: ArticleRunService = Depends(get_article_run_service),
) -> ArticleRunStatusResponse:
    return await service.resume_outline(run_id, payload)


@router.get("/{run_id}/events")
async def stream_article_run_events(
    run_id: str,
    response: Response,
    service: ArticleRunService = Depends(get_article_run_service),
) -> StreamingResponse:
    events = await service.list_events(run_id)
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"

    async def event_generator() -> AsyncIterator[str]:
        for event in events:
            yield format_sse(event)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


def format_sse(event: RunEventRead) -> str:
    data = json.dumps(
        {
            "id": event.id,
            "run_id": event.run_id,
            "event": event.event,
            "sequence": event.sequence,
            "created_at": event.created_at.isoformat(),
            "data": event.data,
        },
        ensure_ascii=False,
    )
    return f"id: {event.id}\nevent: {event.event}\ndata: {data}\n\n"
