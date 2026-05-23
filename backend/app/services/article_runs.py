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
from app.models.users import User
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
from app.services.editorial.style_presets import ArticleStyleResolver, style_summary
from app.services.membership import MembershipPolicyService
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
        settings = get_settings()
        membership_service = MembershipPolicyService(session=self.session, settings=settings)
        user = await self._current_user_model()
        membership_context = await membership_service.get_context(user=user)
        await self._ensure_concurrent_run_allowed(
            tier=membership_context.tier,
            max_concurrent=settings.vip_max_concurrent_runs,
        )
        membership = await membership_service.snapshot(user=user)
        await membership_service.ensure_visual_preferences_allowed(
            user=user,
            providers=list(payload.visual_preference),
        )
        resolved_style = ArticleStyleResolver().resolve(
            article_style=payload.article_style,
            tone=payload.tone,
        )
        input_json = payload.model_dump(mode="json")
        input_json["article_style"] = resolved_style.profile.id
        input_json["style_source"] = resolved_style.source
        input_json["style_profile_snapshot"] = resolved_style.profile.model_dump(mode="json")
        input_json["membership"] = membership.model_dump(mode="json")
        input_json["plan"] = membership.plan
        input_json["membership_limits"] = {
            "max_concurrent_runs": settings.vip_max_concurrent_runs,
            "max_asset_slots": membership_service.max_asset_slots_for_context(membership_context),
        }
        article = Article(
            id=new_prefixed_id("article"),
            user_id=self.current_user.id,
            topic=payload.topic,
            status=(
                ArticleStatus.generating.value
                if payload.hitl_mode == "auto"
                else ArticleStatus.draft.value
            ),
        )
        run = ArticleRun(
            id=new_prefixed_id("run"),
            article_id=article.id,
            user_id=self.current_user.id,
            status=RunStatus.created.value,
            input_json=input_json,
            state_json={},
        )
        self.session.add_all([article, run])
        await self.session.flush()
        await membership_service.consume_or_record_usage(
            user=user,
            usage_type="article_generation",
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
        await self._append_event(
            run_id=run.id,
            event="editorial.style.resolved",
            data={"run_id": run.id, **style_summary(resolved_style)},
        )
        await self._dispatch_generation(run, background_tasks=background_tasks)
        await self.session.commit()
        return ArticleRunCreated(
            run_id=run.id,
            article_id=article.id,
            status=RunStatus(run.status),
            events_url=f"/api/articles/runs/{run.id}/events",
        )

    async def _ensure_concurrent_run_allowed(self, *, tier: str, max_concurrent: int) -> None:
        if tier == "admin":
            return
        limit = max(1, max_concurrent if tier == "vip" else 1)
        active_statuses = [
            RunStatus.created.value,
            RunStatus.running.value,
            RunStatus.waiting_title.value,
            RunStatus.waiting_outline.value,
            RunStatus.waiting_asset_plan.value,
            RunStatus.generating_body.value,
            RunStatus.generating_assets.value,
        ]
        active_count = await self.session.scalar(
            select(func.count(ArticleRun.id)).where(
                ArticleRun.user_id == self.current_user.id,
                ArticleRun.status.in_(active_statuses),
            )
        )
        if int(active_count or 0) >= limit:
            raise AppError(
                status_code=429,
                code="membership_concurrent_run_limit",
                detail="当前同时进行的创作任务已达到会员保护上限，请稍后再试。",
                extra={"limit": limit, "tier": tier},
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
        article = await self.session.get(Article, run.article_id)
        if article is None:
            raise AppError(
                status_code=500,
                code="article_missing",
                detail="创作任务关联文章不存在。",
            )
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
        article.status = ArticleStatus.generating.value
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

    async def resume_asset_plan(
        self,
        run_id: str,
        payload: ResumeAssetPlanRequest | dict[str, Any],
        *,
        background_tasks: BackgroundTasks | None = None,
    ) -> ArticleRunStatusResponse:
        request = (
            payload
            if isinstance(payload, ResumeAssetPlanRequest)
            else ResumeAssetPlanRequest.model_validate(payload)
        )
        run = await self._get_owned_run(run_id)
        if run.status != RunStatus.waiting_asset_plan.value:
            self._raise_invalid_state(run, expected=RunStatus.waiting_asset_plan)
        validated_slots = await self._validated_asset_plan_slots(run, request)
        previous = run.status
        approved_plan = {"slots": validated_slots}
        run.state_json = {
            **(run.state_json or {}),
            "approved_asset_plan": approved_plan,
            "asset_plan_review": {
                "required": True,
                "status": "approved" if request.decision == "approve" else "skipped",
                "feedback": request.feedback,
            },
        }
        run.status = RunStatus.generating_assets.value
        await self._append_event(
            run_id=run.id,
            event="run.status.changed",
            data={
                "run_id": run.id,
                "from_status": previous,
                "to_status": run.status,
            },
        )
        disabled_count = len([slot for slot in request.slots if not slot.enabled])
        if disabled_count:
            await self._append_event(
                run_id=run.id,
                event="asset.slot.disabled",
                data={"disabled_count": disabled_count},
            )
        await self._append_event(
            run_id=run.id,
            event="asset.plan.resumed",
            data={
                "run_id": run.id,
                "slot_count": len(validated_slots),
                "feedback": request.feedback,
            },
        )
        await self._dispatch_generation(run, background_tasks=background_tasks)
        return self._status_response(run)

    async def revise_asset_plan(
        self,
        run_id: str,
        payload: ReviseAssetPlanRequest,
    ) -> AssetPlanRevisionResponse:
        run = await self._get_owned_run(run_id)
        if run.status != RunStatus.waiting_asset_plan.value:
            self._raise_invalid_state(run, expected=RunStatus.waiting_asset_plan)
        state = run.state_json or {}
        plan = state.get("asset_plan")
        if not isinstance(plan, dict) or not isinstance(plan.get("slots"), list):
            raise AppError(
                status_code=409,
                code="asset_plan_missing",
                detail="当前任务没有待审配图方案。",
            )
        slots = list(plan["slots"])
        max_slots = payload.max_slots if payload.max_slots is not None else len(slots)
        revised_slots: list[dict[str, Any]] = []
        for slot in slots[:max_slots]:
            if not isinstance(slot, dict):
                continue
            revised = dict(slot)
            instruction = payload.instruction
            if "减少" in instruction and any(
                provider in revised.get("provider_preference", [])
                for provider in ["bing_meme", "giphy", "imgflip", "local_meme_template"]
            ):
                revised["provider_preference"] = ["svg"]
                revised["visual_type"] = "concept_svg"
            if "真实" in instruction:
                revised["provider_preference"] = ["pexels"]
                revised["visual_type"] = "real_photo"
                revised["image_role"] = "real_scene"
                revised["concreteness_level"] = "specific_scene"
                revised["svg_allowed"] = False
                revised["svg_allowed_reason"] = None
                provider_constraints = revised.get("provider_constraints")
                if not isinstance(provider_constraints, dict):
                    provider_constraints = {}
                provider_constraints.update(
                    {
                        "image_role": "real_scene",
                        "concreteness_level": "specific_scene",
                        "svg_allowed": False,
                    }
                )
                revised["provider_constraints"] = provider_constraints
            revised_slots.append(revised)
        revised_plan = {"slots": revised_slots}
        review_state = state.get("asset_plan_review")
        if not isinstance(review_state, dict):
            review_state = {}
        run.state_json = {
            **state,
            "asset_plan": revised_plan,
            "asset_plan_review": {
                **review_state,
                "status": "revised",
                "feedback": payload.instruction,
            },
        }
        await self._append_event(
            run_id=run.id,
            event="asset.plan.updated",
            data={
                "run_id": run.id,
                "slot_count": len(revised_slots),
                "change_summary": "已根据用户指令调整待审配图方案。",
            },
        )
        await self.session.commit()
        return AssetPlanRevisionResponse(
            run_id=run.id,
            asset_plan=revised_plan,
            change_summary="已根据用户指令调整待审配图方案。",
        )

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

    async def _validated_asset_plan_slots(
        self,
        run: ArticleRun,
        request: ResumeAssetPlanRequest,
    ) -> list[dict[str, Any]]:
        if request.decision == "skip":
            return []
        state = run.state_json or {}
        blocks = state.get("body_semantic_blocks")
        if not isinstance(blocks, list):
            raise AppError(
                status_code=409,
                code="asset_plan_missing",
                detail="当前任务缺少正文语义段落，无法确认配图方案。",
            )
        block_ids = {
            block.get("block_id")
            for block in blocks
            if isinstance(block, dict) and isinstance(block.get("block_id"), str)
        }
        enabled_slots = [slot for slot in request.slots if slot.enabled]
        max_asset_slots = int(
            (run.input_json or {}).get("membership_limits", {}).get(
                "max_asset_slots",
                get_settings().max_asset_slots_per_article,
            )
        )
        if len(enabled_slots) > max_asset_slots:
            raise AppError(
                status_code=422,
                code="asset_plan_invalid_slot",
                detail="配图槽数量超过当前系统限制。",
                extra={"limit": max_asset_slots},
            )
        visual_preferences: list[str] = []
        validated_slots: list[dict[str, Any]] = []
        for slot in enabled_slots:
            if slot.target_block_id not in block_ids:
                raise AppError(
                    status_code=422,
                    code="asset_plan_block_not_found",
                    detail="配图槽绑定的目标段落不存在。",
                )
            slot_payload = slot.model_dump(mode="json", exclude={"enabled"})
            validated_slots.append(slot_payload)
            visual_preferences.extend(slot_payload["provider_preference"])
        await MembershipPolicyService(
            session=self.session,
            settings=get_settings(),
        ).ensure_visual_preferences_allowed(
            user=await self._current_user_model(),
            providers=list(dict.fromkeys(visual_preferences)),
        )
        return validated_slots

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

    async def _current_user_model(self) -> User:
        user = await self.session.get(User, self.current_user.id)
        if user is None:
            raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
        return user

    def _raise_invalid_state(self, run: ArticleRun, *, expected: RunStatus) -> None:
        raise AppError(
            status_code=409,
            code="invalid_run_state",
            detail=f"当前任务状态为 {run.status}，需要 {expected.value} 后才能继续。",
            extra={"current_status": run.status, "expected_status": expected.value},
        )
