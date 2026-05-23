from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.client import AIClient
from app.ai.editorial_schemas import (
    BodyQualityReport,
    ClaimLedger,
    EditorialBrief,
    EditorialQualityReport,
    ReaderJourneyPlan,
    VisualNarrativeReport,
)
from app.ai.schemas import (
    AssetPlacementResult,
    BodyResult,
    BodySection,
    MarkdownSemanticBlock,
    OutlineResult,
    OutlineSection,
    TitleResult,
    VisualAssetPlan,
    VisualSlotPlan,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.base import utc_now
from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus
from app.services.agent_execution_logs import AgentExecutionLogger
from app.services.article_composer import ArticleComposer
from app.services.editorial.claims import ClaimLedgerBuilder
from app.services.editorial.planner import EditorialPlanner
from app.services.editorial.quality import (
    BodyQualityGate,
    FinalEditorialQualityGate,
    OutlineQualityGate,
    RepairPolicy,
    TitleQualityGate,
)
from app.services.editorial.style_presets import (
    ArticleStyleProfile,
    ArticleStyleResolver,
    ResolvedArticleStyle,
    style_summary,
)
from app.services.editorial.visuals import VisualNarrativeGate, VisualNarrativePlanner
from app.services.images.orchestrator import VisualAssetOrchestrator
from app.services.markdown_semantics import MarkdownSemanticParser
from app.services.run_events import RunEventPublisher

TERMINAL_STATUSES = {
    RunStatus.completed.value,
    RunStatus.failed.value,
    RunStatus.cancelled.value,
}

_SchemaModel = TypeVar("_SchemaModel", bound=BaseModel)

_STRUCTURED_JSON_SYSTEM_PROMPT = (
    "你是文章创作流水线中的结构化 JSON API。"
    "你必须只返回一个 JSON 对象，不能返回 Markdown、代码块、解释文字或多余字段。"
    "返回字段名、嵌套层级、数组结构和数据类型必须严格符合用户提供的 JSON Schema。"
)

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "ai" / "prompts"
_PROMPT_TEMPLATE_BY_AGENT = {
    "title_agent": "title_agent",
    "outline_agent": "outline_agent",
    "body_agent": "body_agent",
    "asset_analysis_agent": "asset_analysis_agent",
    "asset_generation_agent": "asset_generation_agent",
    "editorial_quality_gate": "editorial_quality_gate",
}

_MEME_PROVIDERS = {"bing_meme", "giphy", "imgflip", "local_meme_template"}


class ArticleCreationRunner:
    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        log_sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.events = RunEventPublisher(session=session, auto_commit=True)
        self.agent_logger = AgentExecutionLogger(
            session=session,
            sessionmaker=log_sessionmaker,
            events=self.events,
            settings=settings,
        )
        self.ai = AIClient(settings=settings)
        self.asset_orchestrator = VisualAssetOrchestrator(
            session=session,
            settings=settings,
            events=self.events,
            ai_client=self.ai,
        )
        self.markdown_parser = MarkdownSemanticParser()
        self.article_composer = ArticleComposer()
        self.editorial_planner = EditorialPlanner()
        self.title_quality_gate = TitleQualityGate()
        self.outline_quality_gate = OutlineQualityGate()
        self.body_quality_gate = BodyQualityGate()
        self.claim_ledger_builder = ClaimLedgerBuilder()
        self.visual_narrative_planner = VisualNarrativePlanner()
        self.visual_narrative_gate = VisualNarrativeGate()
        self.final_editorial_quality_gate = FinalEditorialQualityGate()
        self.repair_policy = RepairPolicy(max_attempts=settings.editorial_max_repair_attempts)
        from app.workflows.article_creation.orchestrator import ArticleCreationOrchestrator

        self.orchestrator = ArticleCreationOrchestrator(runtime=self)

    async def run(self, run_id: str) -> None:
        await self.orchestrator.run(run_id)

    async def _run_title_phase(self, run: ArticleRun, article: Article) -> None:
        await self._set_status(run, RunStatus.running)
        if run.started_at is None:
            run.started_at = utc_now()
            await self.events.publish(
                run_id=run.id,
                event="run.started",
                data={
                    "run_id": run.id,
                    "article_id": article.id,
                    "started_at": run.started_at.isoformat(),
                },
            )

        brief, journey = await self._ensure_editorial_context(run)
        title_result = await self._generate_title(run)
        title_quality_report = await self._check_title_quality(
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
        await self.events.publish(
            run_id=run.id,
            event="title.candidates.created",
            data=title_result.model_dump(),
        )
        if _hitl_mode(run) == "required":
            await self._set_status(run, RunStatus.waiting_title)
            await self._publish_hitl_required(run, hitl_type="title")
            await self.session.commit()
            return

        selected_title = _select_title(title_result)
        run.selected_title = selected_title
        article.title = selected_title
        run.state_json = {
            **(run.state_json or {}),
            "selected_title": selected_title,
        }
        await self.events.publish(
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
        await self.session.commit()

    async def _run_outline_phase(self, run: ArticleRun) -> None:
        if not run.selected_title:
            raise AppError(
                status_code=409,
                code="title_not_confirmed",
                detail="请先确认标题后再生成大纲。",
            )

        brief, journey = await self._ensure_editorial_context(run)
        outline_result = await self._generate_outline(run, run.selected_title)
        outline_quality_report = await self._check_outline_quality(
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
        await self.events.publish(
            run_id=run.id,
            event="outline.created",
            data=outline_result.model_dump(),
        )
        if _hitl_mode(run) == "required":
            await self._set_status(run, RunStatus.waiting_outline)
            await self._publish_hitl_required(run, hitl_type="outline")
            await self.session.commit()
            return

        approved_outline = [item.model_dump() for item in outline_result.outline]
        run.approved_outline_json = approved_outline
        run.state_json = {
            **(run.state_json or {}),
            "approved_outline": approved_outline,
        }
        await self._set_status(run, RunStatus.generating_body)
        await self.events.publish(
            run_id=run.id,
            event="hitl.resumed",
            data={
                "run_id": run.id,
                "hitl": "outline",
                "hitl_type": "outline",
                "mode": "auto",
            },
        )
        await self.session.commit()

    async def _run_body_and_asset_phase(self, run: ArticleRun, article: Article) -> None:
        if not run.selected_title:
            raise AppError(
                status_code=409,
                code="title_not_confirmed",
                detail="请先确认标题后再生成正文。",
        )
        outline_result = _outline_result_from_run(run)
        brief, journey = await self._ensure_editorial_context(run)

        body_result = await self._generate_body(run, run.selected_title, outline_result)
        body_quality_report = await self._check_body_quality(
            run=run,
            body_result=body_result,
            outline_result=outline_result,
            brief=brief,
            journey=journey,
        )
        claim_ledger = await self._build_and_check_claims(run=run, body_result=body_result)
        run.state_json = {
            **(run.state_json or {}),
            "body": body_result.model_dump(),
            "body_quality_report": body_quality_report.model_dump(),
            "claim_ledger": claim_ledger.model_dump(),
        }
        await self.events.publish(
            run_id=run.id,
            event="body.completed",
            data={"word_count": sum(section.word_count for section in body_result.sections)},
        )

        semantic_blocks = self.markdown_parser.parse_body(body_result)
        run.state_json = {
            **(run.state_json or {}),
            "body_semantic_blocks": [block.model_dump() for block in semantic_blocks],
        }
        await self.events.publish(
            run_id=run.id,
            event="asset.semantic_blocks.created",
            data={
                "block_count": len(semantic_blocks),
                "section_count": len({block.section_id for block in semantic_blocks}),
            },
        )

        asset_plan = await self._plan_assets(
            run,
            run.selected_title,
            outline_result,
            body_result,
            semantic_blocks,
        )
        asset_plan, visual_report = await self._check_visual_plan(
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
        await self.events.publish(
            run_id=run.id,
            event="asset.plan.created",
            data=asset_plan.model_dump(),
        )
        if _asset_plan_review_required(run):
            await self._set_status(run, RunStatus.waiting_asset_plan)
            run.state_json = {
                **(run.state_json or {}),
                "asset_plan_review": {
                    "required": True,
                    "status": "waiting",
                    "feedback": None,
                },
            }
            await self.events.publish(
                run_id=run.id,
                event="asset.plan.review_required",
                data={
                    "run_id": run.id,
                    "slots": [slot.model_dump() for slot in asset_plan.slots],
                    "max_slots": _max_asset_slots_for_run(run, self.settings),
                },
            )
            await self.session.commit()
            return

        await self._set_status(run, RunStatus.generating_assets)
        run.state_json = {
            **(run.state_json or {}),
            "approved_asset_plan": asset_plan.model_dump(),
        }
        await self._run_asset_generation_phase(run, article)

    async def _run_asset_generation_phase(self, run: ArticleRun, article: Article) -> None:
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
        asset_results, placements = await self._generate_assets(run, article, asset_plan)
        resolved_style = await self._ensure_style_context(run)

        composed = self.article_composer.compose(
            markdown=body_result.full_markdown,
            blocks=semantic_blocks,
            placements=placements,
        )
        final_editorial_report = await self._check_final_editorial_quality(
            run=run,
            asset_results=asset_results,
        )
        version = await self._create_version(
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
        await self.events.publish(
            run_id=run.id,
            event="article.version.created",
            data={"article_id": article.id, "version_id": version.id},
        )
        await self.events.publish(
            run_id=run.id,
            event="run.completed",
            data={"run_id": run.id, "article_id": article.id, "version_id": version.id},
        )
        await self.session.commit()

    async def _get_run(self, run_id: str) -> ArticleRun:
        run = await self.session.get(ArticleRun, run_id)
        if run is None:
            raise AppError(status_code=404, code="run_not_found", detail="创作任务不存在。")
        return run

    async def _get_article(self, article_id: str) -> Article:
        article = await self.session.get(Article, article_id)
        if article is None:
            raise AppError(
                status_code=500,
                code="article_missing",
                detail="创作任务关联文章不存在。",
            )
        return article

    async def _set_status(self, run: ArticleRun, status: RunStatus) -> None:
        previous = run.status
        if previous == status.value:
            return
        run.status = status.value
        await self.events.publish(
            run_id=run.id,
            event="run.status.changed",
            data={"run_id": run.id, "from_status": previous, "to_status": status.value},
        )
        await self.session.flush()

    async def _complete_schema_json(
        self,
        *,
        schema: type[_SchemaModel],
        model: str,
        messages: list[dict[str, str]],
        fallback: dict[str, Any],
        temperature: float = 0.4,
    ) -> _SchemaModel:
        attempts = max(0, self.settings.ai_semantic_max_retries) + 1
        current_messages = messages
        last_payload: Any = None
        last_error: Exception | None = None

        for attempt in range(attempts):
            try:
                last_payload = await self.ai.complete_json(
                    model=model,
                    messages=current_messages,
                    fallback=fallback,
                    temperature=temperature,
                )
                return schema.model_validate(last_payload)
            except (ValidationError, ValueError, TypeError) as exc:
                last_error = exc
                if attempt >= attempts - 1:
                    break
                current_messages = _repair_schema_messages(
                    schema=schema,
                    original_messages=messages,
                    invalid_payload=last_payload,
                    error=exc,
                )

        return schema.model_validate(
            _fallback_with_schema_error(fallback=fallback, error=last_error)
        )

    async def _generate_title(self, run: ArticleRun) -> TitleResult:
        model = self.settings.deepseek_model_fast
        resolved_style = await self._ensure_style_context(run)
        profile = resolved_style.profile
        payload = run.input_json
        topic = payload["topic"]
        title = _fallback_title(topic=topic, profile=profile)
        fallback = {
            "brief": {
                "topic": topic,
                "audience": payload.get("audience"),
                "angle": _fallback_angle(profile),
                "tone": payload.get("tone") or profile.tone_profile.voice,
            },
            "candidates": _fallback_title_candidates(topic=topic, title=title, profile=profile),
            "recommended_candidate_id": "title_1",
        }
        prompt = (
            "请根据下面的文章创作需求生成 2-4 个中文长文标题候选，并推荐一个最佳标题。\n"
            f"选题：{topic}\n"
            f"目标读者：{payload.get('audience') or '中文读者'}\n"
            f"语气：{payload.get('tone') or profile.tone_profile.voice}\n"
            f"{resolved_style.prompt_instruction}"
        )
        async with self.agent_logger.observe_agent(
            run=run,
            agent_name="title_agent",
            node_name="title_agent",
            model=model,
            provider=_provider_for_model(model),
            prompt_version=_prompt_version_for_agent(
                agent_name="title_agent",
                version=self.settings.editorial_prompt_version,
            ),
            prompt=prompt,
            input_data={
                "topic": topic,
                "audience": payload.get("audience"),
                "tone": payload.get("tone"),
                "article_style": resolved_style.profile.id,
            },
            metadata={"schema_name": "TitleResult", "temperature": 0.4},
        ) as execution:
            result = await self._complete_schema_json(
                schema=TitleResult,
                model=model,
                messages=_schema_messages(TitleResult, prompt),
                fallback=fallback,
            )
            self._record_agent_audit(
                run=run,
                agent_name="title_agent",
                schema_name="TitleResult",
                model=model,
                temperature=0.4,
            )
            execution.set_output(
                output_summary=result.candidates[0].title,
                output_data=result.model_dump(),
            )
        return result

    async def _generate_outline(self, run: ArticleRun, selected_title: str) -> OutlineResult:
        model = self.settings.deepseek_model_fast
        resolved_style = await self._ensure_style_context(run)
        profile = resolved_style.profile
        topic = run.input_json["topic"]
        fallback = {
            "outline": _fallback_outline(topic=topic, profile=profile),
            "summary": (
                f"文章围绕《{selected_title}》展开，"
                f"按「{profile.label}」组织结构，{profile.outline_rules.pacing}"
            ),
        }
        prompt = (
            "请为中文长文生成可直接写作的大纲，要求结构清晰、每节有明确写作目标和配图提示。\n"
            f"文章标题：《{selected_title}》\n"
            f"选题：{topic}\n"
            f"目标读者：{run.input_json.get('audience') or '中文读者'}\n"
            f"期望字数：{run.input_json.get('expected_length') or 3000}\n"
            f"{resolved_style.prompt_instruction}"
        )
        async with self.agent_logger.observe_agent(
            run=run,
            agent_name="outline_agent",
            node_name="outline_agent",
            model=model,
            provider=_provider_for_model(model),
            prompt_version=_prompt_version_for_agent(
                agent_name="outline_agent",
                version=self.settings.editorial_prompt_version,
            ),
            prompt=prompt,
            input_data={
                "selected_title": selected_title,
                "topic": topic,
                "expected_length": run.input_json.get("expected_length"),
                "article_style": resolved_style.profile.id,
            },
            metadata={"schema_name": "OutlineResult", "temperature": 0.4},
        ) as execution:
            result = await self._complete_schema_json(
                schema=OutlineResult,
                model=model,
                messages=_schema_messages(OutlineResult, prompt),
                fallback=fallback,
            )
            self._record_agent_audit(
                run=run,
                agent_name="outline_agent",
                schema_name="OutlineResult",
                model=model,
                temperature=0.4,
            )
            execution.set_output(output_summary=result.summary, output_data=result.model_dump())
        return result

    async def _generate_body(
        self,
        run: ArticleRun,
        selected_title: str,
        outline_result: OutlineResult,
    ) -> BodyResult:
        model = self.settings.deepseek_model_pro
        resolved_style = await self._ensure_style_context(run)
        profile = resolved_style.profile
        body_prompt_summary = (
            f"文章标题：《{selected_title}》\n"
            f"选题：{run.input_json['topic']}\n"
            f"章节数：{len(outline_result.outline)}\n"
            f"{resolved_style.prompt_instruction}"
        )
        async with self.agent_logger.observe_agent(
            run=run,
            agent_name="body_agent",
            node_name="body_agent",
            model=model,
            provider=_provider_for_model(model),
            prompt_version=_prompt_version_for_agent(
                agent_name="body_agent",
                version=self.settings.editorial_prompt_version,
            ),
            prompt=body_prompt_summary,
            input_data={
                "selected_title": selected_title,
                "outline": outline_result.model_dump(),
                "article_style": resolved_style.profile.id,
            },
            metadata={"schema_name": "BodyResult", "temperature": 0.4},
        ) as execution:
            sections: list[BodySection] = []
            full_parts = [f"# {selected_title}\n\n"]
            for section_index, section in enumerate(outline_result.outline):
                await self.events.publish(
                    run_id=run.id,
                    event="body.section.started",
                    data={"section_id": section.id, "title": section.title},
                )
                fallback = _fallback_section_markdown(
                    section.title,
                    run.input_json["topic"],
                    section.key_points,
                    profile=profile,
                    is_last=section_index == len(outline_result.outline) - 1,
                )
                markdown = ""
                tone = run.input_json.get("tone") or profile.tone_profile.voice
                async for delta in self.ai.stream_text(
                    model=model,
                    messages=[
                        {
                            "role": "user",
                            "content": (
                                "请为下面的中文长文写作一个 Markdown 章节，只输出该章节内容。\n"
                                f"文章标题：《{selected_title}》\n"
                                f"选题：{run.input_json['topic']}\n"
                                f"目标读者：{run.input_json.get('audience') or '中文读者'}\n"
                                f"语气：{tone}\n"
                                f"章节标题：{section.title}\n"
                                f"章节目标：{section.goal}\n"
                                f"关键点：{'、'.join(section.key_points)}\n"
                                f"期望字数：{section.expected_words}\n"
                                f"{resolved_style.prompt_instruction}\n"
                                "要求使用二级标题开头，内容具体、有观点、有可操作建议，避免空泛口号。"
                            ),
                        }
                    ],
                    fallback_text=fallback,
                ):
                    markdown += delta.text
                    await self.events.publish(
                        run_id=run.id,
                        event="body.delta",
                        data={"section_id": section.id, "delta": delta.text},
                    )
                word_count = len(markdown)
                sections.append(
                    BodySection(
                        section_id=section.id,
                        title=section.title,
                        markdown=markdown,
                        word_count=word_count,
                    )
                )
                full_parts.append(markdown)
                full_parts.append("\n\n")
                await self.events.publish(
                    run_id=run.id,
                    event="body.section.completed",
                    data={"section_id": section.id, "word_count": word_count},
                )
            result = BodyResult(sections=sections, full_markdown="".join(full_parts).strip())
            self._record_agent_audit(
                run=run,
                agent_name="body_agent",
                schema_name="BodyResult",
                model=model,
                temperature=0.4,
            )
            execution.set_output(
                output_summary=f"{len(sections)} 个章节",
                output_data={
                    "section_count": len(sections),
                    "character_count": len(result.full_markdown),
                    "sha256": hashlib.sha256(result.full_markdown.encode("utf-8")).hexdigest(),
                },
            )
        return result

    async def _plan_assets(
        self,
        run: ArticleRun,
        selected_title: str,
        outline_result: OutlineResult,
        body_result: BodyResult,
        semantic_blocks: list[MarkdownSemanticBlock],
    ) -> VisualAssetPlan:
        model = self.settings.deepseek_model_fast
        resolved_style = await self._ensure_style_context(run)
        profile = resolved_style.profile
        preferred_providers = _preferred_asset_providers(run)
        max_asset_slots = _max_asset_slots_for_run(run, self.settings)
        fallback_slots = _fallback_visual_slots(
            blocks=semantic_blocks,
            selected_title=selected_title,
            preferred_providers=preferred_providers,
            profile=profile,
            max_slots=max_asset_slots,
        )
        fallback = {"slots": [slot.model_dump() for slot in fallback_slots]}
        prompt = (
            f"请为中文长文规划 1-{max_asset_slots} 个配图槽位。"
            "配图必须绑定具体正文段落，"
            "不能只根据标题泛泛规划，也不能把所有图片放在文章顶部或尾部。\n"
            f"文章标题：《{selected_title}》\n"
            f"大纲：{json.dumps(outline_result.model_dump(), ensure_ascii=False)}\n"
            f"正文：{body_result.full_markdown[:6000]}\n"
            "可选正文段落锚点："
            f"{_semantic_blocks_json(semantic_blocks)}\n"
            f"优先 provider：{preferred_providers}\n"
            f"{resolved_style.prompt_instruction}"
        )
        async with self.agent_logger.observe_agent(
            run=run,
            agent_name="asset_analysis_agent",
            node_name="asset_analysis_agent",
            model=model,
            provider=_provider_for_model(model),
            prompt_version=_prompt_version_for_agent(
                agent_name="asset_analysis_agent",
                version=self.settings.editorial_prompt_version,
            ),
            prompt=prompt,
            input_data={
                "selected_title": selected_title,
                "outline": outline_result.model_dump(),
                "semantic_block_count": len(semantic_blocks),
                "preferred_providers": preferred_providers,
                "max_asset_slots": max_asset_slots,
            },
            metadata={"schema_name": "VisualAssetPlan", "temperature": 0.4},
        ) as execution:
            result = await self._complete_schema_json(
                schema=VisualAssetPlan,
                model=model,
                messages=_schema_messages(VisualAssetPlan, prompt),
                fallback=fallback,
            )
            result = _normalize_visual_asset_plan(result)
            result = _ensure_preferred_provider_coverage(
                plan=result,
                fallback_slots=fallback_slots,
                preferred_providers=preferred_providers,
                max_slots=max_asset_slots,
            )
            self._record_agent_audit(
                run=run,
                agent_name="asset_analysis_agent",
                schema_name="VisualAssetPlan",
                model=model,
                temperature=0.4,
            )
            execution.set_output(
                output_summary=f"{len(result.slots)} 个配图槽",
                output_data=result.model_dump(),
            )
        return result

    async def _generate_assets(
        self,
        run: ArticleRun,
        article: Article,
        asset_plan: VisualAssetPlan,
    ) -> tuple[list[dict[str, Any]], list[AssetPlacementResult]]:
        model = "multi-provider-asset-orchestrator"
        asset_plan_payload = _asset_plan_log_payload(asset_plan)
        prompt = (
            "根据已批准的 VisualAssetPlan 调度多素材 provider 生成、下载或渲染配图，"
            "并返回可写入文章正文的 AssetPlacementResult 列表。"
        )
        async with self.agent_logger.observe_agent(
            run=run,
            agent_name="asset_generation_agent",
            node_name="asset_generation_agent",
            model=model,
            provider=_provider_for_model(model),
            prompt_version=_prompt_version_for_agent(
                agent_name="asset_generation_agent",
                version=self.settings.editorial_prompt_version,
            ),
            prompt=prompt,
            input_data={
                "asset_plan": asset_plan_payload,
                "article_id": article.id,
            },
            metadata={"schema_name": "AssetPlacementResult[]", "temperature": 0.0},
        ) as execution:
            results, placements = await self.asset_orchestrator.generate_assets(
                run=run,
                article=article,
                asset_plan=asset_plan,
            )
            self._record_agent_audit(
                run=run,
                agent_name="asset_generation_agent",
                schema_name="AssetPlacementResult[]",
                model=model,
                temperature=0.0,
            )
            execution.set_output(
                output_summary=f"{len(results)} 个素材",
                output_data={
                    "asset_count": len(results),
                    "providers": [
                        item.get("provider")
                        for item in results
                        if isinstance(item, dict) and item.get("provider")
                    ],
                    "placement_count": len(placements),
                },
            )
        return results, placements

    async def _create_version(
        self,
        *,
        article: Article,
        title: str,
        outline: list[dict[str, Any]],
        content_markdown: str,
        asset_results: list[dict[str, Any]],
        content_json: dict[str, Any] | None = None,
    ) -> ArticleVersion:
        result = await self.session.execute(
            select(func.count(ArticleVersion.id)).where(ArticleVersion.article_id == article.id)
        )
        version_no = int(result.scalar_one() or 0) + 1
        version = ArticleVersion(
            id=new_prefixed_id("version"),
            article_id=article.id,
            version_no=version_no,
            title=title,
            outline_json=outline,
            content_json=content_json
            or {
                "type": "markdown",
                "assets": asset_results,
                "markdown": content_markdown,
            },
            content_markdown=content_markdown,
            status=ArticleVersionStatus.completed.value,
            created_by="system",
        )
        self.session.add(version)
        await self.session.flush()
        return version

    async def _ensure_editorial_context(
        self,
        run: ArticleRun,
    ) -> tuple[EditorialBrief, ReaderJourneyPlan]:
        await self._ensure_style_context(run)
        state = run.state_json or {}
        existing_brief = state.get("editorial_brief")
        existing_journey = state.get("reader_journey_plan")
        if isinstance(existing_brief, dict) and isinstance(existing_journey, dict):
            return (
                EditorialBrief.model_validate(existing_brief),
                ReaderJourneyPlan.model_validate(existing_journey),
            )

        brief = self.editorial_planner.build_brief(run.input_json or {})
        journey = self.editorial_planner.build_reader_journey(brief)
        run.state_json = {
            **state,
            "editorial_brief": brief.model_dump(),
            "reader_journey_plan": journey.model_dump(),
            "prompt_versions": {
                "title_agent": self.settings.editorial_prompt_version,
                "outline_agent": self.settings.editorial_prompt_version,
                "body_agent": self.settings.editorial_prompt_version,
                "asset_analysis_agent": self.settings.editorial_prompt_version,
                "asset_generation_agent": self.settings.editorial_prompt_version,
                "editorial_quality_gate": self.settings.editorial_prompt_version,
                "article_style": brief.style_version,
            },
        }
        await self.events.publish(
            run_id=run.id,
            event="editorial.brief.created",
            data=brief.model_dump(),
        )
        await self.session.flush()
        return brief, journey

    async def _ensure_style_context(self, run: ArticleRun) -> ResolvedArticleStyle:
        payload = run.input_json or {}
        had_snapshot = isinstance(payload.get("style_profile_snapshot"), dict)
        resolved = ArticleStyleResolver().from_payload(payload)
        normalized_input = {
            **payload,
            "article_style": resolved.profile.id,
            "style_source": resolved.source,
            "style_profile_snapshot": resolved.profile.model_dump(mode="json"),
        }
        if normalized_input != payload:
            run.input_json = normalized_input
            await self.session.flush()
        if not had_snapshot:
            await self.events.publish(
                run_id=run.id,
                event="editorial.style.resolved",
                data={"run_id": run.id, **style_summary(resolved)},
            )
        return resolved

    async def _check_title_quality(
        self,
        *,
        run: ArticleRun,
        title_result: TitleResult,
        brief: EditorialBrief,
    ) -> EditorialQualityReport:
        report = self.title_quality_gate.check(title_result=title_result, brief=brief)
        await self.events.publish(
            run_id=run.id,
            event="editorial.title.checked",
            data=report.model_dump(),
        )
        await self._record_repair_suggestion(run=run, report=report)
        return report

    async def _check_outline_quality(
        self,
        *,
        run: ArticleRun,
        outline_result: OutlineResult,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
    ) -> EditorialQualityReport:
        report = self.outline_quality_gate.check(
            outline_result=outline_result,
            brief=brief,
            journey=journey,
        )
        await self.events.publish(
            run_id=run.id,
            event="editorial.outline.checked",
            data=report.model_dump(),
        )
        await self._record_repair_suggestion(run=run, report=report)
        return report

    async def _check_body_quality(
        self,
        *,
        run: ArticleRun,
        body_result: BodyResult,
        outline_result: OutlineResult,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
    ) -> BodyQualityReport:
        report = self.body_quality_gate.check(
            body_result=body_result,
            outline_result=outline_result,
            brief=brief,
            journey=journey,
        )
        for section_report in report.section_reports:
            await self.events.publish(
                run_id=run.id,
                event="editorial.body.section.checked",
                data=section_report.model_dump(),
            )
        await self._record_repair_suggestion(run=run, report=report)
        return report

    async def _build_and_check_claims(
        self,
        *,
        run: ArticleRun,
        body_result: BodyResult,
    ) -> ClaimLedger:
        if not self.settings.editorial_claim_check_enabled:
            ledger = ClaimLedger()
            await self.events.publish(
                run_id=run.id,
                event="editorial.claims.created",
                data=ledger.model_dump(),
            )
            await self.events.publish(
                run_id=run.id,
                event="editorial.claims.checked",
                data=ledger.model_dump(),
            )
            return ledger

        ledger = self.claim_ledger_builder.build(body_result)
        await self.events.publish(
            run_id=run.id,
            event="editorial.claims.created",
            data=ledger.model_dump(),
        )
        checked = self.claim_ledger_builder.check(ledger)
        await self.events.publish(
            run_id=run.id,
            event="editorial.claims.checked",
            data=checked.model_dump(),
        )
        return checked

    async def _check_visual_plan(
        self,
        *,
        run: ArticleRun,
        asset_plan: VisualAssetPlan,
        brief: EditorialBrief,
        journey: ReaderJourneyPlan,
        semantic_blocks: list[MarkdownSemanticBlock],
    ) -> tuple[VisualAssetPlan, VisualNarrativeReport]:
        enriched = self.visual_narrative_planner.enrich_plan(
            plan=asset_plan,
            brief=brief,
            journey=journey,
            semantic_blocks=semantic_blocks,
        )
        report = self.visual_narrative_gate.check(plan=enriched, semantic_blocks=semantic_blocks)
        await self.events.publish(
            run_id=run.id,
            event="editorial.visual.plan.checked",
            data=report.model_dump(),
        )
        await self._record_repair_suggestion(run=run, report=report)
        return enriched, report

    async def _check_final_editorial_quality(
        self,
        *,
        run: ArticleRun,
        asset_results: list[dict[str, Any]],
    ):
        state = run.state_json or {}
        title_report = EditorialQualityReport.model_validate(state["title_quality_report"])
        outline_report = EditorialQualityReport.model_validate(state["outline_quality_report"])
        body_report = BodyQualityReport.model_validate(state["body_quality_report"])
        claim_ledger = ClaimLedger.model_validate(state.get("claim_ledger") or {})
        visual_payload = state.get("visual_narrative_report")
        visual_report = (
            VisualNarrativeReport.model_validate(visual_payload)
            if isinstance(visual_payload, dict)
            else None
        )
        report = self.final_editorial_quality_gate.check(
            title_report=title_report,
            outline_report=outline_report,
            body_report=body_report,
            claim_ledger=claim_ledger,
            visual_report=visual_report,
            asset_results=asset_results,
            min_score=self.settings.editorial_min_final_score,
        )
        await self.events.publish(
            run_id=run.id,
            event="editorial.final.checked",
            data=report.model_dump(),
        )
        await self._record_repair_suggestion(run=run, report=report)
        return report

    async def _record_repair_suggestion(
        self,
        *,
        run: ArticleRun,
        report: EditorialQualityReport,
    ) -> None:
        if report.passed or not report.issue_codes:
            return
        state = run.state_json or {}
        history = list(state.get("repair_history") or [])
        attempt = (
            sum(
                1
                for item in history
                if isinstance(item, dict) and item.get("stage") == report.stage
            )
            + 1
        )
        item = self.repair_policy.next_history_item(
            stage=report.stage,
            reason=report.issue_codes[0],
            attempt=attempt,
            action="record_repair_suggestion",
        )
        if item is None:
            await self.events.publish(
                run_id=run.id,
                event="editorial.review_required",
                data={
                    "stage": report.stage,
                    "issue_codes": report.issue_codes,
                    "score": report.score,
                },
            )
            return
        await self.events.publish(
            run_id=run.id,
            event="editorial.repair.started",
            data=item.model_dump(),
        )
        history.append(item.model_dump())
        run.state_json = {**state, "repair_history": history}
        await self.events.publish(
            run_id=run.id,
            event="editorial.repair.completed",
            data={
                **item.model_dump(),
                "repair_suggestions": report.repair_suggestions,
            },
        )

    def _record_agent_audit(
        self,
        *,
        run: ArticleRun,
        agent_name: str,
        schema_name: str,
        model: str,
        temperature: float,
    ) -> None:
        state = run.state_json or {}
        audit = dict(state.get("agent_audit") or {})
        prompt_version = _prompt_version_for_agent(
            agent_name=agent_name,
            version=self.settings.editorial_prompt_version,
        )
        resolved_style = _resolved_style_for_run(run)
        audit[agent_name] = {
            "agent_name": agent_name,
            "prompt_version": prompt_version,
            "prompt_hash": _prompt_hash(prompt_version),
            "schema_name": schema_name,
            "schema_version": "v1",
            "model": model,
            "provider": _provider_for_model(model),
            "temperature": temperature,
            "transport_retries": self.settings.ai_transport_max_retries,
            "semantic_retries": self.settings.ai_semantic_max_retries,
            "article_style": resolved_style.profile.id,
            "style_version": resolved_style.profile.version,
            "finish_reason": "completed",
        }
        run.state_json = {**state, "agent_audit": audit}

    async def _mark_failed(self, *, run_id: str, error: Exception) -> None:
        run = await self.session.get(ArticleRun, run_id)
        if run is None:
            return
        run.status = RunStatus.failed.value
        run.error_code = getattr(error, "code", "article_generation_failed")
        run.error_message = str(error)
        run.completed_at = utc_now()
        await self.events.publish(
            run_id=run.id,
            event="run.failed",
            data={"error_code": run.error_code, "error_message": run.error_message},
        )
        await self.session.commit()

    async def _publish_hitl_required(self, run: ArticleRun, *, hitl_type: str) -> None:
        data = {"run_id": run.id, "hitl": hitl_type, "hitl_type": hitl_type, "status": run.status}
        await self.events.publish(run_id=run.id, event="hitl.required", data=data)
        await self.events.publish(run_id=run.id, event="hitl.waiting", data=data)


def _resolved_style_for_run(run: ArticleRun) -> ResolvedArticleStyle:
    return ArticleStyleResolver().from_payload(run.input_json or {})


def _fallback_title(*, topic: str, profile: ArticleStyleProfile) -> str:
    compact_topic = _compact_topic_for_title(topic)
    return {
        "default": f"{compact_topic}：从收藏到行动系统",
        "practical_guide": f"{compact_topic}实用指南：5步转成行动",
        "deep_analysis": f"{compact_topic}的变化：机制、边界与判断",
        "story_insight": f"我重新理解{compact_topic}：从场景到行动",
        "opinion_column": f"别再只谈工具，{compact_topic}要看行动方式",
        "case_review": f"{compact_topic}复盘：关键动作与清单",
        "light_social": f"{compact_topic}没那么复杂：先做一个小动作",
    }.get(profile.id, f"{compact_topic}：从收藏到行动系统")


def _compact_topic_for_title(topic: str, *, max_chars: int = 16) -> str:
    normalized = topic.strip().replace(" ", "")
    if "AI" in normalized and "凑字数" in normalized:
        if "普通创作者" in normalized:
            return "普通创作者如何用AI停止凑字数"
        return "如何用AI停止凑字数"
    compact = (
        normalized
        .replace("如何把", "如何")
        .replace("从凑字数变成稳定产出好文章的系统", "从凑字数到好文章系统")
        .replace("变成稳定产出好文章的系统", "变成好文章系统")
        .replace("稳定产出", "产出")
    )
    if len(compact) <= max_chars:
        return compact
    return compact[:max_chars].rstrip("，。；：、")


def _fallback_angle(profile: ArticleStyleProfile) -> str:
    return {
        "default": "从信息收藏转向行动闭环",
        "practical_guide": "把抽象选题拆成可执行步骤",
        "deep_analysis": "分析变化机制、事实边界和下一步判断",
        "story_insight": "从具体场景进入，再提炼可复用洞察",
        "opinion_column": "提出鲜明判断并交代边界",
        "case_review": "用复盘结构提炼可迁移经验",
        "light_social": "用轻松表达降低理解门槛",
    }.get(profile.id, "从信息收藏转向行动闭环")


def _fallback_title_candidates(
    *,
    topic: str,
    title: str,
    profile: ArticleStyleProfile,
) -> list[dict[str, Any]]:
    style_label = (
        profile.title_rules.allowed_patterns[0]
        if profile.title_rules.allowed_patterns
        else profile.label
    )
    suspense_hook = (
        profile.title_rules.required_signals[0]
        if profile.title_rules.required_signals
        else "如何真正行动？"
    )
    compact_topic = _compact_topic_for_title(topic)
    return [
        {
            "id": "title_1",
            "title": title,
            "style": style_label,
            "reason": f"符合「{profile.label}」的标题要求，突出{_fallback_angle(profile)}。",
            "pain_point": "信息越收藏越多，却很难转化成行动。",
            "suspense_hook": suspense_hook,
            "promise": "给读者一套可以理解并尝试的方法。",
            "clickbait_risk": "low",
            "attraction_score": 88,
            "relevance_score": 94,
        },
        {
            "id": "title_2",
            "title": f"停止空泛讨论：重新理解{compact_topic}",
            "style": profile.label,
            "reason": "用反差引出读者痛点，并明确文章风格。",
            "pain_point": "知道概念很多，但缺少适合自己的表达路径。",
            "suspense_hook": "换一种写法后，文章会解决什么问题？",
            "promise": "按风格给出结构、例子和行动建议。",
            "clickbait_risk": "low",
            "attraction_score": 84,
            "relevance_score": 90,
        },
    ]


def _fallback_outline(*, topic: str, profile: ArticleStyleProfile) -> list[dict[str, Any]]:
    expected_words = [650, 900, 900, 550, 500]
    outline: list[dict[str, Any]] = []
    for index, role in enumerate(profile.outline_rules.preferred_structure[:5], start=1):
        key_points = _key_points_for_style_role(profile=profile, role=role)
        outline.append(
            {
                "id": f"section_{index}",
                "title": _section_title_for_style_role(topic=topic, profile=profile, role=role),
                "goal": f"完成「{profile.label}」中的{role}任务。",
                "key_points": key_points,
                "expected_words": expected_words[index - 1],
                "visual_hint": _visual_hint_for_style(profile),
                "pacing": profile.outline_rules.pacing,
                "reader_emotion": _reader_emotion_for_style(profile),
                "example_seed": profile.outline_rules.example_requirement,
                "fact_need": profile.body_rules.evidence_rule,
                "image_role": profile.visual_rules.preferred_visual_roles[0]
                if profile.visual_rules.preferred_visual_roles
                else "structure",
            }
        )
    return outline


def _section_title_for_style_role(
    *,
    topic: str,
    profile: ArticleStyleProfile,
    role: str,
) -> str:
    if profile.id == "practical_guide":
        return {
            "问题": f"为什么你在{topic}上总是卡住",
            "原则": "先建立一个能执行的小原则",
            "步骤": "把想法落成行动的 5 个步骤",
            "示例": "把这套方法放进一天的真实场景",
            "行动清单": "今天就能开始的行动清单",
        }.get(role, role)
    if profile.id == "deep_analysis":
        return {
            "现象": f"{topic}正在发生什么变化",
            "机制": "真正起作用的机制是什么",
            "影响": "它会影响哪些人和哪些流程",
            "边界": "它不能解决什么问题",
            "判断": "下一步应该如何判断",
        }.get(role, role)
    if profile.id == "story_insight":
        return {
            "具体场景": "从一个熟悉的收藏夹场景说起",
            "真实困扰": "真正困扰人的不是工具不够",
            "关键变化": f"{topic}改变的是下一步行动",
            "可复用方法": "把洞察变成一个轻方法",
            "回到读者": "回到你今天能做的一件事",
        }.get(role, role)
    if profile.id == "case_review":
        return {
            "案例背景": "先把案例背景说清楚",
            "关键动作": "真正推动变化的几个动作",
            "结果反馈": "结果如何看，不能只看表面",
            "成败原因": "这次复盘里最值得记住的原因",
            "可复用清单": "可以迁移到自己的清单",
        }.get(role, role)
    return f"{role}：{topic}中的关键一层"


def _key_points_for_style_role(*, profile: ArticleStyleProfile, role: str) -> list[str]:
    if profile.id == "practical_guide":
        return [role, "具体步骤", "读者可执行动作"]
    if profile.id == "deep_analysis":
        return [role, "业务场景", "事实边界", "审慎判断"]
    if profile.id == "story_insight":
        return [role, "具体场景", "可复用洞察"]
    if profile.id == "opinion_column":
        return [role, "核心论据", "边界说明"]
    if profile.id == "case_review":
        return [role, "案例动作", "复盘教训"]
    if profile.id == "light_social":
        return [role, "短段落", "轻量建议"]
    return [role, "具体例子", "行动建议"]


def _visual_hint_for_style(profile: ArticleStyleProfile) -> str:
    visual_type = (
        profile.visual_rules.preferred_visual_types[0]
        if profile.visual_rules.preferred_visual_types
        else "concept_svg"
    )
    return f"{profile.label}配图，优先使用 {visual_type}"


def _reader_emotion_for_style(profile: ArticleStyleProfile) -> str:
    return {
        "default": "被理解，并看到行动路径",
        "practical_guide": "清楚、可执行、愿意马上试",
        "deep_analysis": "获得可信判断和边界感",
        "story_insight": "被代入、产生共鸣",
        "opinion_column": "被观点激发，但看到边界",
        "case_review": "看懂案例，也知道如何迁移",
        "light_social": "轻松理解，没有压力",
    }.get(profile.id, "被理解，并看到行动路径")


def _asset_plan_log_payload(asset_plan: Any) -> dict[str, Any]:
    if isinstance(asset_plan, BaseModel):
        return asset_plan.model_dump()

    slots = []
    for slot in getattr(asset_plan, "slots", []):
        if isinstance(slot, BaseModel):
            slots.append(slot.model_dump())
        elif isinstance(slot, dict):
            slots.append(dict(slot))
        elif hasattr(slot, "__dict__"):
            slots.append(dict(vars(slot)))
        else:
            slots.append({"value": str(slot)})
    return {"slots": slots}


def _schema_messages(schema: type[BaseModel], task: str) -> list[dict[str, str]]:
    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    return [
        {"role": "system", "content": _STRUCTURED_JSON_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"{task}\n\n"
                "必须严格符合下面的 JSON Schema。只返回最终 JSON 对象，不要返回 schema 本身。\n"
                f"{schema_json}"
            ),
        },
    ]


def _repair_schema_messages(
    *,
    schema: type[BaseModel],
    original_messages: list[dict[str, str]],
    invalid_payload: Any,
    error: Exception,
) -> list[dict[str, str]]:
    original_task = "\n".join(message["content"] for message in original_messages)
    invalid_json = json.dumps(invalid_payload, ensure_ascii=False, default=str)
    schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    return [
        {"role": "system", "content": _STRUCTURED_JSON_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "上一次返回的 JSON 不符合目标 schema，"
                "请根据原始任务重新生成一份完全合规的 JSON。\n\n"
                f"原始任务：\n{original_task}\n\n"
                f"上一次返回：\n{invalid_json}\n\n"
                f"校验错误：\n{error}\n\n"
                "目标 JSON Schema：\n"
                f"{schema_json}"
            ),
        },
    ]


def _fallback_with_schema_error(
    *,
    fallback: dict[str, Any],
    error: Exception | None,
) -> dict[str, Any]:
    if error is None:
        return fallback
    return {
        **fallback,
        "_schema_fallback_reason": str(error)[:500],
    }


def _semantic_blocks_json(blocks: list[MarkdownSemanticBlock]) -> str:
    return json.dumps([block.model_dump() for block in blocks], ensure_ascii=False)


def _outline_result_from_run(run: ArticleRun) -> OutlineResult:
    state_json = run.state_json or {}
    outline_result = state_json.get("outline_result")
    summary = (
        outline_result.get("summary")
        if isinstance(outline_result, dict) and isinstance(outline_result.get("summary"), str)
        else "用户已确认文章大纲。"
    )
    outline_payload = run.approved_outline_json
    if not outline_payload and isinstance(outline_result, dict):
        outline_payload = outline_result.get("outline")
    if not isinstance(outline_payload, list) or not outline_payload:
        raise AppError(
            status_code=409,
            code="outline_not_confirmed",
            detail="请先确认大纲后再生成正文。",
        )

    sections: list[OutlineSection] = []
    for index, item in enumerate(outline_payload, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or f"第 {index} 节")
        goal = str(item.get("goal") or title)
        key_points = item.get("key_points")
        if not isinstance(key_points, list) or not key_points:
            key_points = [goal]
        visual_hint = item.get("visual_hint")
        sections.append(
            OutlineSection(
                id=str(item.get("id") or f"section_{index}"),
                title=title,
                goal=goal,
                key_points=[str(point) for point in key_points],
                expected_words=int(item.get("expected_words") or 600),
                visual_hint=visual_hint if isinstance(visual_hint, str) else None,
            )
        )

    if not sections:
        raise AppError(
            status_code=409,
            code="outline_not_confirmed",
            detail="请先确认有效大纲后再生成正文。",
        )
    return OutlineResult(outline=sections, summary=summary)


def _body_result_from_run(run: ArticleRun) -> BodyResult:
    body_payload = (run.state_json or {}).get("body")
    if not isinstance(body_payload, dict):
        raise AppError(
            status_code=409,
            code="body_not_generated",
            detail="当前任务缺少正文结果，无法继续生成配图。",
        )
    return BodyResult.model_validate(body_payload)


def _semantic_blocks_from_run(run: ArticleRun) -> list[MarkdownSemanticBlock]:
    blocks_payload = (run.state_json or {}).get("body_semantic_blocks")
    if not isinstance(blocks_payload, list):
        raise AppError(
            status_code=409,
            code="body_semantic_blocks_missing",
            detail="当前任务缺少正文语义段落，无法继续生成配图。",
        )
    return [MarkdownSemanticBlock.model_validate(block) for block in blocks_payload]


def _asset_plan_from_run(run: ArticleRun) -> VisualAssetPlan:
    state = run.state_json or {}
    plan_payload = state.get("approved_asset_plan") or state.get("asset_plan")
    if not isinstance(plan_payload, dict):
        raise AppError(
            status_code=409,
            code="asset_plan_missing",
            detail="当前任务缺少配图方案，无法继续生成配图。",
        )
    return _normalize_visual_asset_plan(VisualAssetPlan.model_validate(plan_payload))


def _select_title(title_result: TitleResult) -> str:
    for candidate in title_result.candidates:
        if candidate.id == title_result.recommended_candidate_id:
            return candidate.title
    return title_result.candidates[0].title


def _hitl_mode(run: ArticleRun) -> str:
    if run.input_json.get("hitl_mode") == "required":
        return "required"
    return "auto"


def _asset_plan_review_required(run: ArticleRun) -> bool:
    return bool(run.input_json.get("asset_plan_review"))


def _preferred_asset_providers(run: ArticleRun) -> list[str]:
    visual_preference = run.input_json.get("visual_preference")
    if not isinstance(visual_preference, list):
        return ["pexels", "openverse", "pixabay", "svg"]
    providers: list[str] = []
    allowed = (
        "pexels",
        "unsplash",
        "pixabay",
        "openverse",
        "nano_banana",
        "openai_image",
        "mermaid",
        "iconify",
        "local_meme_template",
        "imgflip",
        "bing_meme",
        "giphy",
        "svg",
    )
    for provider in visual_preference:
        if not isinstance(provider, str):
            continue
        normalized = _normalize_provider_name(provider)
        if normalized in allowed and normalized not in providers:
            providers.append(normalized)
    return providers or ["pexels", "openverse", "pixabay", "svg"]


def _preferred_asset_provider(run: ArticleRun) -> str:
    return _preferred_asset_providers(run)[0]


def _first_visual_block(blocks: list[MarkdownSemanticBlock]) -> MarkdownSemanticBlock:
    for block in blocks:
        if block.block_type == "paragraph" and block.paragraph_index is not None:
            return block
    if not blocks:
        raise AppError(
            status_code=500,
            code="body_semantic_blocks_missing",
            detail="正文语义段落解析失败，无法规划配图。",
        )
    return blocks[0]


def _fallback_visual_slot(
    *,
    slot_id: str,
    block: MarkdownSemanticBlock,
    selected_title: str,
    preferred_provider: str,
    profile: ArticleStyleProfile | None = None,
) -> VisualSlotPlan:
    profile = profile or ArticleStyleResolver().resolve(
        article_style="default",
        tone=None,
    ).profile
    query = _search_query_for_block(selected_title=selected_title, block=block)
    provider_preference = [preferred_provider]
    meme_provider = preferred_provider in _MEME_PROVIDERS
    has_meme_intent = _block_has_meme_intent(block=block, selected_title=selected_title)
    if meme_provider and has_meme_intent:
        provider_preference.append("nano_banana")
    if meme_provider and not has_meme_intent:
        visual_type, intent_tags = "concept_svg", []
        image_role = "concept_model"
        concreteness_level = "abstract_concept"
        visual_intent = f"用清晰信息图表达段落内容：{block.excerpt}"
        negative_prompt = (
            "meme, reaction face, joke template, cartoon smiley, unrelated beach, "
            "generic stock photo, watermark, text logo"
        )
        must_avoid = [
            "beach",
            "sunset",
            "unrelated",
            "meme",
            "reaction face",
            "cartoon smiley",
        ]
        provider_constraints = {
            "requested_provider": preferred_provider,
            "meme_intent_missing": True,
            "fallback_provider": "svg",
            "image_role": image_role,
            "concreteness_level": concreteness_level,
            "svg_allowed": True,
            "svg_allowed_reason": "严肃段落不适合表情包，改用受控概念图表达。",
        }
    else:
        visual_type, intent_tags = _visual_type_for_provider(preferred_provider)
        image_role, concreteness_level = _image_role_for_visual_type(visual_type)
        visual_intent = f"围绕段落内容配图：{block.excerpt}"
        negative_prompt = "unrelated beach, generic stock photo, watermark, text logo"
        must_avoid = ["beach", "sunset", "unrelated"]
        svg_allowed = visual_type in {"diagram", "chart", "concept_svg", "icon"}
        provider_constraints = {
            "image_role": image_role,
            "concreteness_level": concreteness_level,
            "svg_allowed": svg_allowed,
        }
        if svg_allowed:
            provider_constraints["svg_allowed_reason"] = "段落适合结构化图解或概念示意。"
    if (
        bool(provider_constraints.get("svg_allowed"))
        and "svg" not in provider_preference
        and not (meme_provider and has_meme_intent)
    ):
        provider_preference.append("svg")
    return VisualSlotPlan(
        slot_id=slot_id,
        section_id=block.section_id,
        target_block_id=block.block_id,
        paragraph_index=block.paragraph_index or 1,
        anchor_hash=block.anchor_hash,
        paragraph_excerpt=block.excerpt,
        visual_intent=visual_intent,
        visual_type=visual_type,
        placement_kind="inline",
        insertion_rule="after_paragraph",
        search_queries=[query],
        generation_prompt=f"{block.excerpt}，适合作为中文长文正文配图，横向构图",
        negative_prompt=negative_prompt,
        alt_text=_alt_text_for_block(block),
        caption=_caption_for_block(block),
        provider_preference=provider_preference,
        aspect_ratio="16:9",
        must_include=_must_include_for_block(block),
        must_avoid=must_avoid,
        match_threshold=70,
        priority=1,
        intent_tags=[*intent_tags, *profile.visual_rules.preferred_visual_roles[:2]],
        style_preset=profile.label,
        image_role=image_role,
        concreteness_level=concreteness_level,
        search_queries_en=[query] if _looks_english_query(query) else [],
        search_queries_zh=[query] if not _looks_english_query(query) else [],
        svg_allowed=bool(provider_constraints.get("svg_allowed")),
        svg_allowed_reason=(
            str(provider_constraints.get("svg_allowed_reason"))
            if provider_constraints.get("svg_allowed_reason")
            else None
        ),
        skip_if_low_relevance=True,
        provider_constraints=provider_constraints,
    )


def _fallback_visual_slots(
    *,
    blocks: list[MarkdownSemanticBlock],
    selected_title: str,
    preferred_providers: list[str],
    profile: ArticleStyleProfile | None = None,
    max_slots: int = 6,
) -> list[VisualSlotPlan]:
    profile = profile or ArticleStyleResolver().resolve(
        article_style="default",
        tone=None,
    ).profile
    visual_blocks = [
        block
        for block in blocks
        if block.block_type == "paragraph" and block.paragraph_index is not None
    ] or blocks
    slots: list[VisualSlotPlan] = []
    for index, provider in enumerate(preferred_providers[:max_slots], start=1):
        block = visual_blocks[(index - 1) % len(visual_blocks)]
        slots.append(
            _fallback_visual_slot(
                slot_id=f"asset_slot_{index}_{provider}",
                block=block,
                selected_title=selected_title,
                preferred_provider=provider,
                profile=profile,
            )
        )
    return slots


def _normalize_visual_asset_plan(plan: VisualAssetPlan) -> VisualAssetPlan:
    return plan.model_copy(
        update={"slots": [_normalize_visual_slot(slot) for slot in plan.slots]}
    )


def _ensure_preferred_provider_coverage(
    *,
    plan: VisualAssetPlan,
    fallback_slots: list[VisualSlotPlan],
    preferred_providers: list[str],
    max_slots: int,
) -> VisualAssetPlan:
    if max_slots <= 0:
        return plan.model_copy(update={"slots": []})

    required_providers = preferred_providers[:max_slots]
    slots = list(plan.slots[:max_slots])
    covered = {
        provider
        for provider in (_primary_provider(slot) for slot in slots)
        if provider in required_providers
    }
    missing = [provider for provider in required_providers if provider not in covered]
    if not missing:
        return plan.model_copy(update={"slots": slots})

    fallback_by_provider = {
        provider: slot
        for slot in fallback_slots
        if (provider := _primary_provider(slot)) in missing
    }
    replace_indices = _replaceable_slot_indices(slots, required_providers)
    for provider in missing:
        replacement = fallback_by_provider.get(provider)
        if replacement is None:
            continue
        if len(slots) < max_slots:
            slots.append(replacement)
            continue
        if replace_indices:
            slots[replace_indices.pop(0)] = replacement

    return plan.model_copy(update={"slots": slots})


def _replaceable_slot_indices(
    slots: list[VisualSlotPlan],
    required_providers: list[str],
) -> list[int]:
    indices: list[int] = []
    seen: set[str] = set()
    for index, slot in enumerate(slots):
        provider = _primary_provider(slot)
        if provider not in required_providers or provider in seen:
            indices.append(index)
            continue
        seen.add(provider)
    return indices


def _primary_provider(slot: VisualSlotPlan) -> str:
    return slot.provider_preference[0] if slot.provider_preference else ""


def _normalize_visual_slot(slot: VisualSlotPlan) -> VisualSlotPlan:
    provider_preference: list[str] = []
    for provider in slot.provider_preference:
        normalized = _normalize_provider_name(provider)
        if normalized and normalized not in provider_preference:
            provider_preference.append(normalized)
    if not provider_preference:
        provider_preference.append("svg" if _svg_allowed_for_visual_slot(slot) else "pexels")
    if (
        _svg_allowed_for_visual_slot(slot)
        and "svg" not in provider_preference
        and provider_preference[0] not in _MEME_PROVIDERS
    ):
        provider_preference.append("svg")
    return slot.model_copy(update={"provider_preference": provider_preference})


def _normalize_provider_name(provider: str) -> str:
    return provider.strip().lower()


def _visual_type_for_provider(provider: str) -> tuple[str, list[str]]:
    return {
        "pexels": ("real_photo", []),
        "unsplash": ("real_photo", []),
        "pixabay": ("real_photo", []),
        "openverse": ("real_photo", []),
        "nano_banana": ("generated_image", []),
        "openai_image": ("generated_image", []),
        "mermaid": ("diagram", ["technical", "workflow"]),
        "iconify": ("icon", ["list", "key_points"]),
        "local_meme_template": ("humor_meme", ["humor", "meme"]),
        "imgflip": ("humor_meme", ["humor", "meme"]),
        "bing_meme": ("humor_meme", ["humor", "meme"]),
        "giphy": ("humor_meme", ["humor", "meme"]),
        "svg": ("concept_svg", []),
    }.get(provider, ("concept_svg", []))


def _image_role_for_visual_type(visual_type: str) -> tuple[str, str]:
    mapping = {
        "real_photo": ("real_scene", "specific_scene"),
        "generated_image": ("mood_visual", "specific_scene"),
        "diagram": ("process_diagram", "abstract_concept"),
        "chart": ("data_chart", "abstract_concept"),
        "icon": ("icon_card", "abstract_concept"),
        "concept_svg": ("concept_model", "abstract_concept"),
        "humor_meme": ("humor_meme", "abstract_concept"),
    }
    return mapping.get(visual_type, ("concept_model", "abstract_concept"))


def _looks_english_query(value: str) -> bool:
    return bool(value) and value.isascii()


def _svg_allowed_for_visual_slot(slot: VisualSlotPlan) -> bool:
    explicit = slot.svg_allowed
    if explicit is None and "svg_allowed" in slot.provider_constraints:
        explicit = bool(slot.provider_constraints.get("svg_allowed"))
    if explicit is not None:
        return bool(explicit)

    image_role = str(slot.image_role or slot.provider_constraints.get("image_role") or "")
    concreteness = str(
        slot.concreteness_level
        or slot.provider_constraints.get("concreteness_level")
        or ""
    )
    if image_role in {"entity_photo", "real_scene", "hero_cover"}:
        return False
    if concreteness in {"specific_entity", "specific_scene"}:
        return False
    if slot.visual_type in {"diagram", "chart", "concept_svg", "icon"}:
        return True
    return slot.visual_type not in {"real_photo", "generated_image"}


def _block_has_meme_intent(*, block: MarkdownSemanticBlock, selected_title: str) -> bool:
    text = f"{selected_title} {block.section_title} {block.text} {block.excerpt}".lower()
    keywords = (
        "表情包",
        "meme",
        "reaction",
        "emoji",
        "动图",
        "搞笑",
        "幽默",
        "调侃",
        "吐槽",
        "玩笑",
        "梗图",
        "梗",
        "无奈表情",
        "尴尬表情",
        "崩溃表情",
        "社交传播",
        "轻松表达",
    )
    return any(keyword in text for keyword in keywords)


def _search_query_for_block(*, selected_title: str, block: MarkdownSemanticBlock) -> str:
    text = f"{selected_title} {block.section_title} {block.excerpt}"
    if "深圳湾" in text or "海滨" in text:
        return "Shenzhen Bay Park coastline promenade"
    if "平安" in text or "金融中心" in text:
        return "Shenzhen Ping An Finance Center skyline night"
    if "深圳" in text or "腾讯" in text or "滨海" in text or "科技" in text or "建筑" in text:
        return "Shenzhen technology architecture skyline modern office building"
    if "流程" in text or "步骤" in text or "闭环" in text:
        return "workflow diagram productivity loop knowledge management"
    if "AI" in text or "知识管理" in text:
        return "AI knowledge management workspace notes laptop"
    return selected_title


def _alt_text_for_block(block: MarkdownSemanticBlock) -> str:
    text = f"{block.section_title} {block.excerpt}"
    if "深圳" in text or "腾讯" in text or "建筑" in text:
        return "深圳现代科技建筑外观"
    if "深圳湾" in text or "海滨" in text:
        return "深圳湾公园海滨栈道"
    if "流程" in text or "闭环" in text:
        return "知识管理流程闭环示意图"
    return f"{block.section_title}相关配图"


def _caption_for_block(block: MarkdownSemanticBlock) -> str:
    return f"这张图对应本段关于“{block.excerpt[:48]}”的表达，帮助读者把文字描述转化为具体画面。"


def _must_include_for_block(block: MarkdownSemanticBlock) -> list[str]:
    text = f"{block.section_title} {block.excerpt}"
    if "深圳" in text or "腾讯" in text or "建筑" in text:
        return ["Shenzhen", "building", "technology"]
    if "深圳湾" in text or "海滨" in text:
        return ["Shenzhen", "park", "coastline"]
    if "AI" in text or "知识管理" in text:
        return ["AI", "knowledge", "workspace"]
    return []


def _prompt_version_for_agent(*, agent_name: str, version: str) -> str:
    if version.endswith(".md"):
        return version.removesuffix(".md")
    base_name = _PROMPT_TEMPLATE_BY_AGENT.get(agent_name, agent_name)
    if version.startswith(f"{base_name}_"):
        return version
    return f"{base_name}_{version}"


def _prompt_hash(prompt_version: str) -> str:
    path = _PROMPTS_DIR / f"{prompt_version}.md"
    if not path.exists():
        return "sha256:missing"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"sha256:{digest}"


def _provider_for_model(model: str) -> str:
    if model.startswith("deepseek"):
        return "deepseek"
    if model.startswith("multi-provider"):
        return "orchestrator"
    if model.startswith("gpt") or model.startswith("openai"):
        return "openai"
    return "local"


def _agent_index(agent_name: str) -> int:
    order = {
        "title_agent": 1,
        "outline_agent": 2,
        "body_agent": 3,
        "asset_analysis_agent": 4,
        "asset_generation_agent": 5,
    }
    return order.get(agent_name, 0)


def _fallback_section_markdown(
    title: str,
    topic: str,
    key_points: list[str],
    *,
    profile: ArticleStyleProfile,
    is_last: bool = False,
) -> str:
    points = "、".join(key_points)
    closing = _fallback_closing_interaction(topic=topic, profile=profile) if is_last else ""
    if profile.id == "practical_guide":
        return (
            f"## {title}\n\n"
            f"围绕「{topic}」，这一节先把问题拆成可以执行的动作。"
            f"关键点是 {points}，不要停在概念解释，而要让读者知道下一步做什么。\n\n"
            "可以先列出一个最小步骤：选一个资料入口，提炼一句判断，再写下明天能完成的小任务。"
            "当方法足够轻，知识管理才会从收藏变成行动。\n"
            f"{closing}"
        )
    if profile.id == "deep_analysis":
        return (
            f"## {title}\n\n"
            f"讨论「{topic}」时，不能只说趋势。更重要的是区分现象、机制和边界。"
            f"这一节围绕 {points} 展开，尽量把事实、推断和建议分开表达。"
            "比如一个内容团队想把选题会改成 AI 辅助流程，关键不是立刻相信工具，"
            "而是先看它在哪些环节减少重复判断，再看哪些判断仍需要负责人拍板。\n\n"
            "如果缺少可靠来源，就不应该给出绝对数字或强因果结论。更稳妥的写法，是说明适用条件、"
            "潜在风险和下一步可以观察的信号。你可以先记录一周的选题通过率，再判断这套流程是否真的稳定。\n"
            f"{closing}"
        )
    if profile.id == "story_insight":
        return (
            f"## {title}\n\n"
            f"你可能也遇到过这样的时刻：明明已经收藏了很多关于「{topic}」的内容，"
            "真正要行动时却不知道从哪一步开始。这个细节比宏大判断更接近问题本身。\n\n"
            f"回到 {points}，真正值得记住的不是又多了一个工具，而是我们开始把一个小场景"
            "变成一个可复用的行动提醒。\n"
            f"{closing}"
        )
    if profile.id == "opinion_column":
        return (
            f"## {title}\n\n"
            f"我更愿意把「{topic}」看成一次行动方式的变化，而不是又一轮工具热闹。"
            f"围绕 {points}，真正需要讨论的是：哪些判断站得住，哪些只是情绪化想象。\n\n"
            "这个观点可以鲜明，但边界也要清楚。没有足够证据的地方就不要下绝对结论，"
            "更适合给读者一个判断框架：先看它改变了什么流程，再看它不能替代什么责任。\n"
            f"{closing}"
        )
    if profile.id == "case_review":
        return (
            f"## {title}\n\n"
            f"把「{topic}」放进案例复盘里看，第一步不是急着总结金句，而是还原背景、动作和结果。"
            f"这一节先拆 {points}，看哪些动作真正推动了变化，哪些只是看起来热闹。\n\n"
            "复盘的价值在于可迁移：如果数据不足，就明确这是经验拆解；如果结论成立，"
            "就把它沉淀成下一次项目也能使用的检查清单。\n"
            f"{closing}"
        )
    if profile.id == "light_social":
        return (
            f"## {title}\n\n"
            f"说到「{topic}」，很多人的第一反应是：听起来有用，但好像又有点麻烦。"
            f"其实先别想太重，围绕 {points}，先找到一个今天就能试的小动作就够了。\n\n"
            "比如先整理一条收藏、写下一句判断、顺手生成一个明天能用的小清单。"
            "不需要一下子做完整系统，轻一点，反而更容易坚持。\n"
            f"{closing}"
        )
    return (
        f"## {title}\n\n"
        f"围绕「{topic}」，这一部分先把问题放到真实创作场景里看。"
        f"关键并不是再增加一个工具，而是理解 {points} 这些变化如何影响每天的判断和行动。\n\n"
        "对个人创作者来说，AI 的价值不只是更快地整理资料，而是把松散的信息转化成可以执行的下一步。"
        "当输入、归纳、复盘和行动连接起来，知识管理才真正从收藏夹走向生产力。\n"
        f"{closing}"
    )


def _fallback_closing_interaction(*, topic: str, profile: ArticleStyleProfile) -> str:
    if profile.id == "story_insight":
        return (
            f"\n如果你今天也卡在「{topic}」的第一步，不妨先挑一个小场景试试。"
            "你最想把哪一个写作环节变成稳定动作？可以先从那一处开始。\n"
        )
    if profile.id == "case_review":
        return (
            f"\n回头看「{topic}」，真正有用的不是结论本身，而是你能不能带走一张检查清单。"
            "你会先复盘哪一个动作？\n"
        )
    if profile.id == "opinion_column":
        return (
            f"\n最后再回到「{topic}」：观点可以鲜明，但行动要落地。"
            "你更认同哪一条判断？欢迎把反例也一起写下来。\n"
        )
    return (
        f"\n回到「{topic}」，真正改变结果的往往是今天愿意多做的一小步。"
        "你准备先试哪一步？\n"
    )


def _max_asset_slots_for_run(run: ArticleRun, settings: Settings) -> int:
    limits = (run.input_json or {}).get("membership_limits")
    if isinstance(limits, dict):
        value = limits.get("max_asset_slots")
        if isinstance(value, int) and value > 0:
            return value
    return settings.max_asset_slots_per_article


def _append_assets_to_markdown(markdown: str, asset_results: list[dict[str, Any]]) -> str:
    if not asset_results:
        return markdown
    asset_lines = ["\n\n## 配图建议\n"]
    for asset in asset_results:
        asset_lines.append(
            f"![{asset['alt_text']}]({asset['storage_url']})\n\n{asset['caption']}\n"
        )
    return f"{markdown}{''.join(asset_lines)}"
