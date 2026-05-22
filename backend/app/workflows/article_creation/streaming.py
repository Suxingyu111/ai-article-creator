from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import CurrentUser, _is_expired
from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import hash_token
from app.models.auth import AuthSession
from app.models.base import utc_now
from app.models.enums import UserStatus
from app.models.users import User
from app.schemas.events import RunEventRead
from app.services.article_runs import ArticleRunService

ArticleRunSessionMaker = async_sessionmaker[AsyncSession]


class SSEEventFormatter:
    def event(self, event: RunEventRead) -> str:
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

    def heartbeat(self) -> str:
        return ": keep-alive\n\n"

    def retry(self, milliseconds: int) -> str:
        return f"retry: {milliseconds}\n\n"


class RunEventStreamService:
    def __init__(
        self,
        *,
        settings: Settings,
        sessionmaker: ArticleRunSessionMaker,
        formatter: SSEEventFormatter | None = None,
        poll_interval_seconds: float = 0.5,
        heartbeat_interval_ticks: int = 20,
    ) -> None:
        self.settings = settings
        self.sessionmaker = sessionmaker
        self.formatter = formatter or SSEEventFormatter()
        self.poll_interval_seconds = poll_interval_seconds
        self.heartbeat_interval_ticks = heartbeat_interval_ticks

    async def stream(
        self,
        *,
        run_id: str,
        request: Request,
        follow: bool,
        last_event_id: str | None,
    ) -> AsyncIterator[str]:
        current_user = await self.authenticate(request)
        events = await self.load_snapshot(run_id=run_id, current_user=current_user)
        last_sequence = parse_last_sequence(last_event_id)
        filtered_events = [
            event for event in events if last_sequence is None or event.sequence > last_sequence
        ]
        for event in filtered_events:
            yield self.formatter.event(event)
            last_sequence = event.sequence
        if not follow:
            return

        current_sequence = last_sequence or 0
        idle_ticks = 0
        try:
            while True:
                status_value, new_events = await self.load_follow_events(
                    run_id=run_id,
                    current_user=current_user,
                    sequence=current_sequence,
                )
                if new_events:
                    idle_ticks = 0
                for event in new_events:
                    yield self.formatter.event(event)
                    current_sequence = event.sequence
                if status_value in {"completed", "failed", "cancelled"}:
                    break
                idle_ticks += 1
                if idle_ticks >= self.heartbeat_interval_ticks:
                    yield self.formatter.heartbeat()
                    idle_ticks = 0
                await asyncio.sleep(self.poll_interval_seconds)
        except asyncio.CancelledError:
            return

    async def authenticate(self, request: Request) -> CurrentUser:
        token = request.cookies.get(self.settings.session_cookie_name)
        if not token:
            raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
        session = self.sessionmaker()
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

    async def load_snapshot(
        self,
        *,
        run_id: str,
        current_user: CurrentUser,
    ) -> list[RunEventRead]:
        session = self.sessionmaker()
        try:
            service = ArticleRunService(session=session, current_user=current_user)
            events = await service.list_events(run_id)
            await session.commit()
            return events
        finally:
            await close_session_safely(session)

    async def load_follow_events(
        self,
        *,
        run_id: str,
        current_user: CurrentUser,
        sequence: int,
    ) -> tuple[str, list[RunEventRead]]:
        session = self.sessionmaker()
        try:
            service = ArticleRunService(session=session, current_user=current_user)
            status_value = await service.get_status(run_id)
            events = await service.list_events_after(run_id, sequence)
            await session.commit()
            return status_value.value, events
        finally:
            await close_session_safely(session)


def format_sse(event: RunEventRead) -> str:
    return SSEEventFormatter().event(event)


def parse_last_sequence(last_event_id: str | None) -> int | None:
    if not last_event_id:
        return None
    try:
        return int(last_event_id)
    except ValueError:
        return None


async def close_session_safely(session: AsyncSession) -> None:
    with suppress(SQLAlchemyError, RuntimeError, AttributeError, asyncio.CancelledError):
        await session.close()
