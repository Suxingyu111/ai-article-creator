import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import (
    CurrentUser,
    _is_expired,
    get_current_user,
    get_db_session,
    get_settings_dependency,
    require_csrf,
)
from app.core.config import Settings
from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.security import hash_token
from app.models.auth import AuthSession
from app.models.base import utc_now
from app.models.enums import UserStatus
from app.models.users import User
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
    current_user = await authenticate_event_stream_user(request, settings, sessionmaker)
    events = await load_events_snapshot(
        run_id=run_id,
        current_user=current_user,
        sessionmaker=sessionmaker,
    )

    async def event_generator() -> AsyncIterator[str]:
        last_sequence = parse_last_sequence(last_event_id)
        filtered_events = [
            event for event in events if last_sequence is None or event.sequence > last_sequence
        ]
        for event in filtered_events:
            yield format_sse(event)
            last_sequence = event.sequence
        if not follow:
            return
        current_sequence = last_sequence or 0
        try:
            while True:
                status_value, new_events = await load_follow_events(
                    run_id=run_id,
                    current_user=current_user,
                    sequence=current_sequence,
                    sessionmaker=sessionmaker,
                )
                for event in new_events:
                    yield format_sse(event)
                    current_sequence = event.sequence
                if status_value in {
                    "completed",
                    "failed",
                    "cancelled",
                }:
                    break
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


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
    return f"id: {event.sequence}\nevent: {event.event}\ndata: {data}\n\n"


def parse_last_sequence(last_event_id: str | None) -> int | None:
    if not last_event_id:
        return None
    try:
        return int(last_event_id)
    except ValueError:
        return None


async def authenticate_event_stream_user(
    request: Request,
    settings: Settings,
    sessionmaker: ArticleRunSessionMaker,
) -> CurrentUser:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
    session = sessionmaker()
    try:
        result = await session.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.session_token_hash == hash_token(token))
        )
        row = result.one_or_none()
        if row is None:
            raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
        auth_session, user = row
        now = utc_now()
        if auth_session.revoked_at is not None:
            raise AppError(status_code=401, code="session_expired", detail="登录状态已失效。")
        if _is_expired(auth_session.idle_expires_at, now) or _is_expired(
            auth_session.absolute_expires_at,
            now,
        ):
            auth_session.revoked_at = now
            auth_session.revoked_reason = "expired"
            await session.commit()
            raise AppError(status_code=401, code="session_expired", detail="登录状态已过期。")
        if user.status != UserStatus.active.value:
            raise AppError(status_code=403, code="account_disabled", detail="账号当前不可用。")
        auth_session.last_seen_at = now
        await session.commit()
        return CurrentUser(
            id=user.id,
            email=user.email,
            role=user.role,
            status=user.status,
            display_name=user.display_name,
            session_id=auth_session.id,
            csrf_token_hash=auth_session.csrf_token_hash,
        )
    finally:
        await close_session_safely(session)


async def load_events_snapshot(
    *,
    run_id: str,
    current_user: CurrentUser,
    sessionmaker: ArticleRunSessionMaker,
) -> list[RunEventRead]:
    session = sessionmaker()
    try:
        service = ArticleRunService(session=session, current_user=current_user)
        events = await service.list_events(run_id)
        await session.commit()
        return events
    finally:
        await close_session_safely(session)


async def load_follow_events(
    *,
    run_id: str,
    current_user: CurrentUser,
    sequence: int,
    sessionmaker: ArticleRunSessionMaker,
) -> tuple[str, list[RunEventRead]]:
    session = sessionmaker()
    try:
        service = ArticleRunService(session=session, current_user=current_user)
        status_value = await service.get_status(run_id)
        events = await service.list_events_after(run_id, sequence)
        await session.commit()
        return status_value.value, events
    finally:
        await close_session_safely(session)


async def close_session_safely(session: AsyncSession) -> None:
    with suppress(SQLAlchemyError, RuntimeError, AttributeError, asyncio.CancelledError):
        await session.close()
