from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import AIClient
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
from app.models.observability import AgentExecutionLog
from app.services.article_composer import ArticleComposer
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

_MEME_PROVIDERS = {"bing_meme", "giphy", "imgflip", "local_meme_template"}


class ArticleCreationRunner:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.events = RunEventPublisher(session=session, auto_commit=True)
        self.ai = AIClient(settings=settings)
        self.asset_orchestrator = VisualAssetOrchestrator(
            session=session,
            settings=settings,
            events=self.events,
            ai_client=self.ai,
        )
        self.markdown_parser = MarkdownSemanticParser()
        self.article_composer = ArticleComposer()

    async def run(self, run_id: str) -> None:
        run = await self._get_run(run_id)
        if run.status in TERMINAL_STATUSES:
            return
        article = await self._get_article(run.article_id)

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
            await self.session.rollback()
            await self._mark_failed(run_id=run_id, error=exc)
            raise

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

        title_result = await self._generate_title(run)
        run.state_json = {**(run.state_json or {}), "title_result": title_result.model_dump()}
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

        outline_result = await self._generate_outline(run, run.selected_title)
        run.state_json = {
            **(run.state_json or {}),
            "outline_result": outline_result.model_dump(),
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

        body_result = await self._generate_body(run, run.selected_title, outline_result)
        run.state_json = {**(run.state_json or {}), "body": body_result.model_dump()}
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
        run.state_json = {**(run.state_json or {}), "asset_plan": asset_plan.model_dump()}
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

        composed = self.article_composer.compose(
            markdown=body_result.full_markdown,
            blocks=semantic_blocks,
            placements=placements,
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
        await self._log_agent_start(run, "title_agent")
        payload = run.input_json
        topic = payload["topic"]
        title = f"{topic}：从信息收藏到智能行动"
        fallback = {
            "brief": {
                "topic": topic,
                "audience": payload.get("audience"),
                "angle": "从信息收藏转向行动闭环",
                "tone": payload.get("tone"),
            },
            "candidates": [
                {
                    "id": "title_1",
                    "title": title,
                    "style": "观点型",
                    "reason": "突出变化和行动价值，适合中文长文开篇。",
                    "attraction_score": 88,
                    "relevance_score": 94,
                },
                {
                    "id": "title_2",
                    "title": f"停止囤积资料：用 AI 建立{topic}行动系统",
                    "style": "行动型",
                    "reason": "用反差引出用户痛点。",
                    "attraction_score": 84,
                    "relevance_score": 90,
                },
            ],
            "recommended_candidate_id": "title_1",
        }
        result = await self._complete_schema_json(
            schema=TitleResult,
            model=self.settings.deepseek_model_fast,
            messages=_schema_messages(
                TitleResult,
                (
                    "请根据下面的文章创作需求生成 2-4 个中文长文标题候选，并推荐一个最佳标题。\n"
                    f"选题：{topic}\n"
                    f"目标读者：{payload.get('audience') or '中文读者'}\n"
                    f"语气：{payload.get('tone') or '专业但易懂'}"
                ),
            ),
            fallback=fallback,
        )
        await self._log_agent_completed(run, "title_agent", result.candidates[0].title)
        return result

    async def _generate_outline(self, run: ArticleRun, selected_title: str) -> OutlineResult:
        await self._log_agent_start(run, "outline_agent")
        topic = run.input_json["topic"]
        fallback = {
            "outline": [
                {
                    "id": "section_1",
                    "title": "为什么传统知识管理正在失效",
                    "goal": "引出信息收藏与行动断层的痛点",
                    "key_points": ["收藏越来越多", "回看越来越少", "行动闭环缺失"],
                    "expected_words": 650,
                    "visual_hint": "痛点对比图",
                },
                {
                    "id": "section_2",
                    "title": "AI 介入后的三层变化",
                    "goal": "解释 AI 如何帮助筛选、组织和转化信息",
                    "key_points": ["自动摘要", "结构化归档", "行动建议"],
                    "expected_words": 900,
                    "visual_hint": "三层能力图",
                },
                {
                    "id": "section_3",
                    "title": "从工具堆叠到行动闭环",
                    "goal": "给出读者可以照做的实践路径",
                    "key_points": ["输入标准化", "周期复盘", "任务追踪"],
                    "expected_words": 900,
                    "visual_hint": "流程图",
                },
            ],
            "summary": (
                f"文章围绕《{selected_title}》展开，"
                "先讲痛点，再讲能力变化，最后给出实践路径。"
            ),
        }
        result = await self._complete_schema_json(
            schema=OutlineResult,
            model=self.settings.deepseek_model_fast,
            messages=_schema_messages(
                OutlineResult,
                (
                    "请为中文长文生成可直接写作的大纲，要求结构清晰、每节有明确写作目标和配图提示。\n"
                    f"文章标题：《{selected_title}》\n"
                    f"选题：{topic}\n"
                    f"目标读者：{run.input_json.get('audience') or '中文读者'}\n"
                    f"期望字数：{run.input_json.get('expected_length') or 3000}"
                ),
            ),
            fallback=fallback,
        )
        await self._log_agent_completed(run, "outline_agent", result.summary)
        return result

    async def _generate_body(
        self,
        run: ArticleRun,
        selected_title: str,
        outline_result: OutlineResult,
    ) -> BodyResult:
        await self._log_agent_start(run, "body_agent")
        sections: list[BodySection] = []
        full_parts = [f"# {selected_title}\n\n"]
        for section in outline_result.outline:
            await self.events.publish(
                run_id=run.id,
                event="body.section.started",
                data={"section_id": section.id, "title": section.title},
            )
            fallback = _fallback_section_markdown(
                section.title,
                run.input_json["topic"],
                section.key_points,
            )
            markdown = ""
            async for delta in self.ai.stream_text(
                model=self.settings.deepseek_model_pro,
                messages=[
                    {
                        "role": "user",
                        "content": (
                            "请为下面的中文长文写作一个 Markdown 章节，只输出该章节内容。\n"
                            f"文章标题：《{selected_title}》\n"
                            f"选题：{run.input_json['topic']}\n"
                            f"目标读者：{run.input_json.get('audience') or '中文读者'}\n"
                            f"语气：{run.input_json.get('tone') or '专业但易懂'}\n"
                            f"章节标题：{section.title}\n"
                            f"章节目标：{section.goal}\n"
                            f"关键点：{'、'.join(section.key_points)}\n"
                            f"期望字数：{section.expected_words}\n"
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
        await self._log_agent_completed(run, "body_agent", f"{len(sections)} 个章节")
        return result

    async def _plan_assets(
        self,
        run: ArticleRun,
        selected_title: str,
        outline_result: OutlineResult,
        body_result: BodyResult,
        semantic_blocks: list[MarkdownSemanticBlock],
    ) -> VisualAssetPlan:
        await self._log_agent_start(run, "asset_analysis_agent")
        preferred_providers = _preferred_asset_providers(run)
        max_asset_slots = _max_asset_slots_for_run(run, self.settings)
        fallback_slots = _fallback_visual_slots(
            blocks=semantic_blocks,
            selected_title=selected_title,
            preferred_providers=preferred_providers,
            max_slots=max_asset_slots,
        )
        fallback = {"slots": [slot.model_dump() for slot in fallback_slots]}
        result = await self._complete_schema_json(
            schema=VisualAssetPlan,
            model=self.settings.deepseek_model_fast,
            messages=_schema_messages(
                VisualAssetPlan,
                (
                    f"请为中文长文规划 1-{max_asset_slots} 个配图槽位。"
                    "配图必须绑定具体正文段落，"
                    "不能只根据标题泛泛规划，也不能把所有图片放在文章顶部或尾部。\n"
                    f"文章标题：《{selected_title}》\n"
                    f"大纲：{json.dumps(outline_result.model_dump(), ensure_ascii=False)}\n"
                    f"正文：{body_result.full_markdown[:6000]}\n"
                    "可选正文段落锚点："
                    f"{_semantic_blocks_json(semantic_blocks)}\n"
                    f"优先 provider：{preferred_providers}"
                ),
            ),
            fallback=fallback,
        )
        result = _normalize_visual_asset_plan(result)
        result = _ensure_preferred_provider_coverage(
            plan=result,
            fallback_slots=fallback_slots,
            preferred_providers=preferred_providers,
            max_slots=max_asset_slots,
        )
        await self._log_agent_completed(
            run,
            "asset_analysis_agent",
            f"{len(result.slots)} 个配图槽",
        )
        return result

    async def _generate_assets(
        self,
        run: ArticleRun,
        article: Article,
        asset_plan: VisualAssetPlan,
    ) -> tuple[list[dict[str, Any]], list[AssetPlacementResult]]:
        await self._log_agent_start(run, "asset_generation_agent")
        results, placements = await self.asset_orchestrator.generate_assets(
            run=run,
            article=article,
            asset_plan=asset_plan,
        )
        await self._log_agent_completed(run, "asset_generation_agent", f"{len(results)} 个素材")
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

    async def _log_agent_start(self, run: ArticleRun, agent_name: str) -> None:
        self.session.add(
            AgentExecutionLog(
                id=new_prefixed_id("aglog"),
                run_id=run.id,
                user_id=run.user_id,
                agent_name=agent_name,
                node_name=agent_name,
                status="running",
                input_summary=run.input_json.get("topic"),
            )
        )
        await self.events.publish(
            run_id=run.id,
            event="agent.started",
            data={"agent_name": agent_name, "agent_index": _agent_index(agent_name)},
        )

    async def _log_agent_completed(
        self,
        run: ArticleRun,
        agent_name: str,
        output_summary: str,
    ) -> None:
        self.session.add(
            AgentExecutionLog(
                id=new_prefixed_id("aglog"),
                run_id=run.id,
                user_id=run.user_id,
                agent_name=agent_name,
                node_name=agent_name,
                status="completed",
                output_summary=output_summary,
            )
        )
        await self.events.publish(
            run_id=run.id,
            event="agent.completed",
            data={"agent_name": agent_name, "agent_index": _agent_index(agent_name)},
        )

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
        return ["svg"]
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
    return providers or ["svg"]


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
) -> VisualSlotPlan:
    query = _search_query_for_block(selected_title=selected_title, block=block)
    provider_preference = [preferred_provider]
    meme_provider = preferred_provider in _MEME_PROVIDERS
    has_meme_intent = _block_has_meme_intent(block=block, selected_title=selected_title)
    if meme_provider and has_meme_intent:
        provider_preference.append("nano_banana")
    if "svg" not in provider_preference and (not meme_provider or not has_meme_intent):
        provider_preference.append("svg")
    if meme_provider and not has_meme_intent:
        visual_type, intent_tags = "concept_svg", []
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
        }
    else:
        visual_type, intent_tags = _visual_type_for_provider(preferred_provider)
        visual_intent = f"围绕段落内容配图：{block.excerpt}"
        negative_prompt = "unrelated beach, generic stock photo, watermark, text logo"
        must_avoid = ["beach", "sunset", "unrelated"]
        provider_constraints = {}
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
        intent_tags=intent_tags,
        provider_constraints=provider_constraints,
    )


def _fallback_visual_slots(
    *,
    blocks: list[MarkdownSemanticBlock],
    selected_title: str,
    preferred_providers: list[str],
    max_slots: int = 6,
) -> list[VisualSlotPlan]:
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
        provider_preference.append("svg")
    if "svg" not in provider_preference and provider_preference[0] not in _MEME_PROVIDERS:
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


def _agent_index(agent_name: str) -> int:
    order = {
        "title_agent": 1,
        "outline_agent": 2,
        "body_agent": 3,
        "asset_analysis_agent": 4,
        "asset_generation_agent": 5,
    }
    return order.get(agent_name, 0)


def _fallback_section_markdown(title: str, topic: str, key_points: list[str]) -> str:
    points = "、".join(key_points)
    return (
        f"## {title}\n\n"
        f"围绕「{topic}」，这一部分先把问题放到真实创作场景里看。"
        f"关键并不是再增加一个工具，而是理解 {points} 这些变化如何影响每天的判断和行动。\n\n"
        "对个人创作者来说，AI 的价值不只是更快地整理资料，而是把松散的信息转化成可以执行的下一步。"
        "当输入、归纳、复盘和行动连接起来，知识管理才真正从收藏夹走向生产力。\n"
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
