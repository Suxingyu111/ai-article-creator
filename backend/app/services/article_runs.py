from typing import Any
from uuid import uuid4

from arq.connections import RedisSettings, create_pool
from fastapi import BackgroundTasks
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleRun
from app.models.base import utc_now
from app.models.enums import ArticleStatus, RunStatus
from app.models.events import RunEvent
from app.schemas.article_runs import (
    ArticleRunCreate,
    ArticleRunCreated,
    ArticleRunDetail,
    ArticleRunStatusResponse,
    ResumeOutlineRequest,
    ResumeTitleRequest,
)
from app.schemas.events import RunEventRead
from app.services.auth import QuotaService
from app.workers.article_generation import generate_article_run


class ArticleRunService:
    def __init__(self, *, session: AsyncSession, current_user: CurrentUser) -> None:
        self.session = session
        self.current_user = current_user

    async def create_run(
        self,
        payload: ArticleRunCreate,
        *,
        background_tasks: BackgroundTasks | None = None,
    ) -> ArticleRunCreated:
        quota_service = QuotaService(session=self.session)
        await quota_service.ensure_visual_preferences_allowed(
            user_id=self.current_user.id,
            visual_preference=list(payload.visual_preference),
        )
        article = Article(
            id=new_prefixed_id("article"),
            user_id=self.current_user.id,
            topic=payload.topic,
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=new_prefixed_id("run"),
            article_id=article.id,
            user_id=self.current_user.id,
            status=RunStatus.created.value,
            input_json=payload.model_dump(mode="json"),
            state_json={},
        )
        self.session.add_all([article, run])
        await self.session.flush()
        await quota_service.consume_quota(
            user_id=self.current_user.id,
            quota_type="article_generation",
            amount=1,
            run_id=run.id,
            reason="create_article_run",
            idempotency_key=f"article_run:{run.id}:article_generation",
        )
        await self._append_event(
            run_id=run.id,
            event="run.created",
            data={"run_id": run.id, "article_id": article.id, "status": run.status},
        )
        await self._dispatch_generation(run, background_tasks=background_tasks)
        await self.session.commit()
        return ArticleRunCreated(
            run_id=run.id,
            article_id=article.id,
            status=RunStatus(run.status),
            events_url=f"/api/articles/runs/{run.id}/events",
        )

    async def get_detail(self, run_id: str) -> ArticleRunDetail:
        run = await self._get_owned_run(run_id)
        article = await self.session.get(Article, run.article_id)
        if article is None:
            raise AppError(
                status_code=500,
                code="article_missing",
                detail="创作任务关联的文章不存在。",
            )
        return ArticleRunDetail(
            run_id=run.id,
            article_id=run.article_id,
            topic=article.topic,
            title=article.title,
            status=RunStatus(run.status),
            input=run.input_json,
            selected_title=run.selected_title,
            approved_outline=run.approved_outline_json,
            started_at=run.started_at,
            completed_at=run.completed_at,
            created_at=run.created_at,
            updated_at=run.updated_at,
            error_code=run.error_code,
            error_message=run.error_message,
        )

    async def cancel(self, run_id: str) -> ArticleRunStatusResponse:
        run = await self._get_owned_run(run_id)
        if run.status == RunStatus.cancelled.value:
            return self._status_response(run)
        if run.status == RunStatus.completed.value:
            raise AppError(
                status_code=409,
                code="invalid_run_state",
                detail="已完成的创作任务不能取消。",
            )
        run.status = RunStatus.cancelled.value
        run.completed_at = utc_now()
        await self._append_event(
            run_id=run.id,
            event="run.cancelled",
            data={"run_id": run.id, "status": run.status},
        )
        await self.session.commit()
        return self._status_response(run)

    async def resume_title(
        self,
        run_id: str,
        payload: ResumeTitleRequest,
        *,
        background_tasks: BackgroundTasks | None = None,
    ) -> ArticleRunStatusResponse:
        run = await self._get_owned_run(run_id)
        if run.status != RunStatus.waiting_title.value:
            self._raise_invalid_state(run, expected=RunStatus.waiting_title)
        article = await self.session.get(Article, run.article_id)
        if article is None:
            raise AppError(
                status_code=500,
                code="article_missing",
                detail="创作任务关联的文章不存在。",
            )
        previous = run.status
        run.selected_title = payload.selected_title
        article.title = payload.selected_title
        run.state_json = {
            **(run.state_json or {}),
            "title_feedback": payload.model_dump(mode="json"),
        }
        run.status = RunStatus.running.value
        await self._append_event(
            run_id=run.id,
            event="run.status.changed",
            data={
                "run_id": run.id,
                "from_status": previous,
                "to_status": run.status,
            },
        )
        await self._append_event(
            run_id=run.id,
            event="hitl.resumed",
            data={
                "run_id": run.id,
                "hitl": "title",
                "selected_title": payload.selected_title,
            },
        )
        await self._dispatch_generation(run, background_tasks=background_tasks)
        return self._status_response(run)

    async def resume_outline(
        self,
        run_id: str,
        payload: ResumeOutlineRequest,
        *,
        background_tasks: BackgroundTasks | None = None,
    ) -> ArticleRunStatusResponse:
        run = await self._get_owned_run(run_id)
        if run.status != RunStatus.waiting_outline.value:
            self._raise_invalid_state(run, expected=RunStatus.waiting_outline)
        previous = run.status
        outline = [item.model_dump(mode="json") for item in payload.outline]
        run.approved_outline_json = outline
        run.state_json = {
            **(run.state_json or {}),
            "outline_feedback": {
                "outline": outline,
                "feedback": payload.feedback,
            },
        }
        run.status = RunStatus.generating_body.value
        await self._append_event(
            run_id=run.id,
            event="run.status.changed",
            data={
                "run_id": run.id,
                "from_status": previous,
                "to_status": run.status,
            },
        )
        await self._append_event(
            run_id=run.id,
            event="hitl.resumed",
            data={"run_id": run.id, "hitl": "outline"},
        )
        await self._dispatch_generation(run, background_tasks=background_tasks)
        return self._status_response(run)

    async def list_events(self, run_id: str) -> list[RunEventRead]:
        await self._get_owned_run(run_id)
        result = await self.session.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .order_by(RunEvent.sequence.asc(), RunEvent.created_at.asc())
        )
        return [
            RunEventRead(
                id=event.id,
                run_id=event.run_id,
                event=event.event,
                sequence=event.sequence,
                created_at=event.created_at,
                data=event.data_json,
            )
            for event in result.scalars()
        ]

    async def list_events_after(self, run_id: str, sequence: int) -> list[RunEventRead]:
        await self._get_owned_run(run_id)
        result = await self.session.execute(
            select(RunEvent)
            .where(RunEvent.run_id == run_id, RunEvent.sequence > sequence)
            .order_by(RunEvent.sequence.asc(), RunEvent.created_at.asc())
        )
        return [
            RunEventRead(
                id=event.id,
                run_id=event.run_id,
                event=event.event,
                sequence=event.sequence,
                created_at=event.created_at,
                data=event.data_json,
            )
            for event in result.scalars()
        ]

    async def get_status(self, run_id: str) -> RunStatus:
        result = await self.session.execute(
            select(ArticleRun.status).where(
                ArticleRun.id == run_id,
                ArticleRun.user_id == self.current_user.id,
            )
        )
        status_value = result.scalar_one_or_none()
        if status_value is None:
            raise AppError(
                status_code=404,
                code="run_not_found",
                detail="创作任务不存在或无权访问。",
            )
        return RunStatus(status_value)

    async def _get_owned_run(self, run_id: str) -> ArticleRun:
        result = await self.session.execute(
            select(ArticleRun).where(
                ArticleRun.id == run_id,
                ArticleRun.user_id == self.current_user.id,
            )
        )
        run = result.scalar_one_or_none()
        if run is None:
            raise AppError(
                status_code=404,
                code="run_not_found",
                detail="创作任务不存在或无权访问。",
            )
        return run

    async def _append_event(self, *, run_id: str, event: str, data: dict[str, Any]) -> RunEvent:
        result = await self.session.execute(
            select(func.max(RunEvent.sequence)).where(RunEvent.run_id == run_id)
        )
        next_sequence = (result.scalar_one_or_none() or 0) + 1
        run_event = RunEvent(
            id=new_prefixed_id("evt"),
            run_id=run_id,
            event=event,
            sequence=next_sequence,
            data_json=data,
        )
        self.session.add(run_event)
        await self.session.flush()
        return run_event

    async def _dispatch_generation(
        self,
        run: ArticleRun,
        *,
        background_tasks: BackgroundTasks | None = None,
    ) -> None:
        settings = get_settings()
        if settings.article_generation_dispatch_mode != "arq":
            if settings.article_generation_dispatch_mode == "local":
                job_id = f"local-article-run:{run.id}:{run.status}:{uuid4().hex[:12]}"
                await self._append_event(
                    run_id=run.id,
                    event="run.queued",
                    data={"run_id": run.id, "job_id": job_id},
                )
                await self.session.commit()
                if background_tasks is None:
                    await generate_article_run({"settings": settings}, run.id)
                else:
                    background_tasks.add_task(generate_article_run, {"settings": settings}, run.id)
                return
            await self.session.commit()
            return
        await self.session.commit()
        redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        job_id = f"article-run:{run.id}:{run.status}:{uuid4().hex[:12]}"
        try:
            await redis.enqueue_job("generate_article_run", run.id, _job_id=job_id)
        finally:
            await redis.aclose()
        await self._append_event(
            run_id=run.id,
            event="run.queued",
            data={"run_id": run.id, "job_id": job_id},
        )
        await self.session.commit()

    def _status_response(self, run: ArticleRun) -> ArticleRunStatusResponse:
        return ArticleRunStatusResponse(
            run_id=run.id,
            article_id=run.article_id,
            status=RunStatus(run.status),
        )

    def _raise_invalid_state(self, run: ArticleRun, *, expected: RunStatus) -> None:
        raise AppError(
            status_code=409,
            code="invalid_run_state",
            detail=f"当前任务状态为 {run.status}，需要 {expected.value} 后才能继续。",
            extra={"current_status": run.status, "expected_status": expected.value},
        )
