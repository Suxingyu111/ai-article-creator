from __future__ import annotations

from typing import Any

from app.models.articles import Article, ArticleRun
from app.models.base import utc_now
from app.models.enums import ArticleStatus, RunStatus
from app.workflows.article_creation.agents import (
    ArticleAgentRegistry,
    build_default_agent_registry,
)
from app.workflows.article_creation.agents.asset_generation import AssetGenerationResult


class ArticleCreationOrchestrator:
    def __init__(
        self,
        *,
        runtime: Any,
        registry: ArticleAgentRegistry | None = None,
    ) -> None:
        self.runtime = runtime
        self.registry = registry or build_default_agent_registry()

    async def run(self, run_id: str) -> None:
        from app.workflows.article_creation.runner import TERMINAL_STATUSES

        run = await self.runtime._get_run(run_id)
        if run.status in TERMINAL_STATUSES:
            return
        article = await self.runtime._get_article(run.article_id)

        try:
            if run.status == RunStatus.created.value:
                await self._run_title_phase(run, article)
            if run.status == RunStatus.running.value:
                await self._run_outline_phase(run)
            if run.status == RunStatus.generating_body.value:
                await self._run_body_and_asset_phase(run, article)
            if run.status == RunStatus.generating_assets.value:
                await self._run_asset_generation_phase(run, article)
        except Exception as exc:
            await self.runtime.session.rollback()
            await self.runtime._mark_failed(run_id=run_id, error=exc)
            raise

    async def _run_title_phase(self, run: ArticleRun, article: Article) -> None:
        from app.workflows.article_creation.runner import _hitl_mode, _select_title

        await self.runtime._set_status(run, RunStatus.running)
        if run.started_at is None:
            run.started_at = utc_now()
            await self.runtime.events.publish(
                run_id=run.id,
                event="run.started",
                data={
                    "run_id": run.id,
                    "article_id": article.id,
                    "started_at": run.started_at.isoformat(),
                },
            )

        brief, journey = await self.runtime._ensure_editorial_context(run)
        title_result = await self.registry.get("title_agent").run(self.runtime, run=run)
        title_quality_report = await self.runtime._check_title_quality(
            run=run,
            title_result=title_result,
            brief=brief,
        )
        run.state_json = {
            **(run.state_json or {}),
            "title_result": title_result.model_dump(),
            "title_quality_report": title_quality_report.model_dump(),
            "reader_journey_plan": journey.model_dump(),
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="title.candidates.created",
            data=title_result.model_dump(),
        )
        if _hitl_mode(run) == "required":
            await self.runtime._set_status(run, RunStatus.waiting_title)
            await self.runtime._publish_hitl_required(run, hitl_type="title")
            await self.runtime.session.commit()
            return

        selected_title = _select_title(title_result)
        run.selected_title = selected_title
        article.title = selected_title
        run.state_json = {**(run.state_json or {}), "selected_title": selected_title}
        await self.runtime.events.publish(
            run_id=run.id,
            event="hitl.resumed",
            data={
                "run_id": run.id,
                "hitl": "title",
                "hitl_type": "title",
                "mode": "auto",
                "selected_title": selected_title,
            },
        )
        await self.runtime.session.commit()

    async def _run_outline_phase(self, run: ArticleRun) -> None:
        from app.core.errors import AppError
        from app.workflows.article_creation.runner import _hitl_mode

        if not run.selected_title:
            raise AppError(
                status_code=409,
                code="title_not_confirmed",
                detail="请先确认标题后再生成大纲。",
            )

        brief, journey = await self.runtime._ensure_editorial_context(run)
        outline_result = await self.registry.get("outline_agent").run(
            self.runtime,
            run=run,
            selected_title=run.selected_title,
        )
        outline_quality_report = await self.runtime._check_outline_quality(
            run=run,
            outline_result=outline_result,
            brief=brief,
            journey=journey,
        )
        run.state_json = {
            **(run.state_json or {}),
            "outline_result": outline_result.model_dump(),
            "outline_quality_report": outline_quality_report.model_dump(),
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="outline.created",
            data=outline_result.model_dump(),
        )
        if _hitl_mode(run) == "required":
            await self.runtime._set_status(run, RunStatus.waiting_outline)
            await self.runtime._publish_hitl_required(run, hitl_type="outline")
            await self.runtime.session.commit()
            return

        approved_outline = [item.model_dump() for item in outline_result.outline]
        run.approved_outline_json = approved_outline
        run.state_json = {**(run.state_json or {}), "approved_outline": approved_outline}
        await self.runtime._set_status(run, RunStatus.generating_body)
        await self.runtime.events.publish(
            run_id=run.id,
            event="hitl.resumed",
            data={"run_id": run.id, "hitl": "outline", "hitl_type": "outline", "mode": "auto"},
        )
        await self.runtime.session.commit()

    async def _run_body_and_asset_phase(self, run: ArticleRun, article: Article) -> None:
        from app.core.errors import AppError
        from app.workflows.article_creation.runner import (
            _asset_plan_review_required,
            _max_asset_slots_for_run,
            _outline_result_from_run,
        )

        if not run.selected_title:
            raise AppError(
                status_code=409,
                code="title_not_confirmed",
                detail="请先确认标题后再生成正文。",
            )
        outline_result = _outline_result_from_run(run)
        brief, journey = await self.runtime._ensure_editorial_context(run)
        body_result = await self.registry.get("body_agent").run(
            self.runtime,
            run=run,
            selected_title=run.selected_title,
            outline_result=outline_result,
        )
        body_quality_report = await self.runtime._check_body_quality(
            run=run,
            body_result=body_result,
            outline_result=outline_result,
            brief=brief,
            journey=journey,
        )
        claim_ledger = await self.runtime._build_and_check_claims(
            run=run,
            body_result=body_result,
        )
        run.state_json = {
            **(run.state_json or {}),
            "body": body_result.model_dump(),
            "body_quality_report": body_quality_report.model_dump(),
            "claim_ledger": claim_ledger.model_dump(),
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="body.completed",
            data={"word_count": sum(section.word_count for section in body_result.sections)},
        )

        semantic_blocks = self.runtime.markdown_parser.parse_body(body_result)
        run.state_json = {
            **(run.state_json or {}),
            "body_semantic_blocks": [block.model_dump() for block in semantic_blocks],
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="asset.semantic_blocks.created",
            data={
                "block_count": len(semantic_blocks),
                "section_count": len({block.section_id for block in semantic_blocks}),
            },
        )
        asset_plan = await self.registry.get("asset_analysis_agent").run(
            self.runtime,
            run=run,
            selected_title=run.selected_title,
            outline_result=outline_result,
            body_result=body_result,
            semantic_blocks=semantic_blocks,
        )
        asset_plan, visual_report = await self.runtime._check_visual_plan(
            run=run,
            asset_plan=asset_plan,
            brief=brief,
            journey=journey,
            semantic_blocks=semantic_blocks,
        )
        run.state_json = {
            **(run.state_json or {}),
            "asset_plan": asset_plan.model_dump(),
            "visual_narrative_report": visual_report.model_dump(),
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="asset.plan.created",
            data=asset_plan.model_dump(),
        )
        if _asset_plan_review_required(run):
            await self.runtime._set_status(run, RunStatus.waiting_asset_plan)
            run.state_json = {
                **(run.state_json or {}),
                "asset_plan_review": {"required": True, "status": "waiting", "feedback": None},
            }
            await self.runtime.events.publish(
                run_id=run.id,
                event="asset.plan.review_required",
                data={
                    "run_id": run.id,
                    "slots": [slot.model_dump() for slot in asset_plan.slots],
                    "max_slots": _max_asset_slots_for_run(run, self.runtime.settings),
                },
            )
            await self.runtime.session.commit()
            return

        await self.runtime._set_status(run, RunStatus.generating_assets)
        run.state_json = {**(run.state_json or {}), "approved_asset_plan": asset_plan.model_dump()}
        await self._run_asset_generation_phase(run, article)

    async def _run_asset_generation_phase(self, run: ArticleRun, article: Article) -> None:
        from app.core.errors import AppError
        from app.services.editorial.style_presets import style_summary
        from app.workflows.article_creation.runner import (
            _asset_plan_from_run,
            _body_result_from_run,
            _outline_result_from_run,
            _semantic_blocks_from_run,
        )

        if not run.selected_title:
            raise AppError(
                status_code=409,
                code="title_not_confirmed",
                detail="请先确认标题后再生成配图。",
            )
        outline_result = _outline_result_from_run(run)
        approved_outline = [item.model_dump() for item in outline_result.outline]
        body_result = _body_result_from_run(run)
        semantic_blocks = _semantic_blocks_from_run(run)
        asset_plan = _asset_plan_from_run(run)
        asset_output = await self.registry.get("asset_generation_agent").run(
            self.runtime,
            run=run,
            article=article,
            asset_plan=asset_plan,
        )
        if not isinstance(asset_output, AssetGenerationResult):
            asset_results, placements = asset_output
        else:
            asset_results, placements = asset_output.asset_results, asset_output.placements
        resolved_style = await self.runtime._ensure_style_context(run)
        composed = self.runtime.article_composer.compose(
            markdown=body_result.full_markdown,
            blocks=semantic_blocks,
            placements=placements,
        )
        final_editorial_report = await self.runtime._check_final_editorial_quality(
            run=run,
            asset_results=asset_results,
        )
        version = await self.runtime._create_version(
            article=article,
            title=run.selected_title,
            outline=approved_outline,
            content_markdown=composed.content_markdown,
            asset_results=asset_results,
            content_json={
                **composed.content_json,
                "assets": asset_results,
                "markdown": composed.content_markdown,
                "editorial_quality": final_editorial_report.model_dump(),
                "editorial_style": style_summary(resolved_style),
            },
        )
        article.current_version_id = version.id
        article.status = ArticleStatus.completed.value
        run.status = RunStatus.completed.value
        run.completed_at = utc_now()
        run.state_json = {
            **(run.state_json or {}),
            "approved_outline": approved_outline,
            "asset_results": asset_results,
            "asset_placements": [placement.model_dump() for placement in placements],
            "article_composer_warnings": composed.warnings,
            "final_editorial_quality_report": final_editorial_report.model_dump(),
            "version_id": version.id,
        }
        await self.runtime.events.publish(
            run_id=run.id,
            event="article.version.created",
            data={"article_id": article.id, "version_id": version.id},
        )
        await self.runtime.events.publish(
            run_id=run.id,
            event="run.completed",
            data={"run_id": run.id, "article_id": article.id, "version_id": version.id},
        )
        await self.runtime.session.commit()
