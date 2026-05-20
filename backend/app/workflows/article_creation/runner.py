from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.client import AIClient
from app.ai.schemas import (
    AssetPlan,
    BodyResult,
    BodySection,
    OutlineResult,
    OutlineSection,
    TitleResult,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.base import utc_now
from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus
from app.models.observability import AgentExecutionLog
from app.services.asset_generation import AssetGenerator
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


class ArticleCreationRunner:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.events = RunEventPublisher(session=session, auto_commit=True)
        self.ai = AIClient(settings=settings)
        self.asset_generator = AssetGenerator(settings=settings)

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
        approved_outline = [item.model_dump() for item in outline_result.outline]

        body_result = await self._generate_body(run, run.selected_title, outline_result)
        run.state_json = {**(run.state_json or {}), "body": body_result.model_dump()}
        await self.events.publish(
            run_id=run.id,
            event="body.completed",
            data={"word_count": sum(section.word_count for section in body_result.sections)},
        )

        await self._set_status(run, RunStatus.generating_assets)
        asset_plan = await self._plan_assets(run, run.selected_title, outline_result, body_result)
        run.state_json = {**(run.state_json or {}), "asset_plan": asset_plan.model_dump()}
        await self.events.publish(
            run_id=run.id,
            event="asset.plan.created",
            data=asset_plan.model_dump(),
        )
        asset_results = await self._generate_assets(run, article, asset_plan)

        final_markdown = _append_assets_to_markdown(body_result.full_markdown, asset_results)
        version = await self._create_version(
            article=article,
            title=run.selected_title,
            outline=approved_outline,
            content_markdown=final_markdown,
            asset_results=asset_results,
        )
        article.current_version_id = version.id
        article.status = ArticleStatus.completed.value
        run.status = RunStatus.completed.value
        run.completed_at = utc_now()
        run.state_json = {
            **(run.state_json or {}),
            "approved_outline": approved_outline,
            "asset_results": asset_results,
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
        _: BodyResult,
    ) -> AssetPlan:
        await self._log_agent_start(run, "asset_analysis_agent")
        first_section = outline_result.outline[0]
        preferred_provider = _preferred_asset_provider(run)
        fallback = {
            "slots": [
                {
                    "id": "asset_slot_1",
                    "section_id": first_section.id,
                    "insert_after_heading": first_section.title,
                    "intent": "展示知识管理从混乱到清晰的变化",
                    "provider": preferred_provider,
                    "query": selected_title,
                    "alt_text": "AI 帮助个人知识管理形成清晰行动闭环",
                    "caption": "AI 让知识管理从信息堆积转向行动闭环。",
                    "priority": 1,
                }
            ]
        }
        result = await self._complete_schema_json(
            schema=AssetPlan,
            model=self.settings.deepseek_model_fast,
            messages=_schema_messages(
                AssetPlan,
                (
                    "请为中文长文规划 1-3 个配图槽位，配图要服务正文理解，优先给出可搜索关键词。\n"
                    f"文章标题：《{selected_title}》\n"
                    f"大纲：{json.dumps(outline_result.model_dump(), ensure_ascii=False)}"
                ),
            ),
            fallback=fallback,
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
        asset_plan: AssetPlan,
    ) -> list[dict[str, Any]]:
        await self._log_agent_start(run, "asset_generation_agent")
        results: list[dict[str, Any]] = []
        for slot in asset_plan.slots:
            await self.events.publish(
                run_id=run.id,
                event="asset.slot.started",
                data={"slot_id": slot.id, "provider": slot.provider},
            )
            generated_asset = await self.asset_generator.generate(run_id=run.id, slot=slot)
            await self.events.publish(
                run_id=run.id,
                event="asset.candidates.created",
                data={
                    "slot_id": slot.id,
                    "provider": generated_asset.provider,
                    "requested_provider": slot.provider,
                    "count": generated_asset.metadata.get("candidate_count", 1),
                },
            )
            asset = Asset(
                id=new_prefixed_id("asset"),
                user_id=run.user_id,
                article_id=article.id,
                run_id=run.id,
                provider=generated_asset.provider,
                asset_type=generated_asset.asset_type,
                title=slot.caption,
                prompt=slot.query,
                source_url=generated_asset.source_url,
                storage_url=generated_asset.storage_url,
                metadata_json={
                    **generated_asset.metadata,
                    "slot_id": slot.id,
                    "section_id": slot.section_id,
                    "alt_text": slot.alt_text,
                    "caption": slot.caption,
                },
            )
            self.session.add(asset)
            await self.session.flush()
            result = {
                "slot_id": slot.id,
                "asset_id": asset.id,
                "provider": asset.provider,
                "asset_type": asset.asset_type,
                "storage_url": asset.storage_url,
                "alt_text": slot.alt_text,
                "caption": slot.caption,
            }
            results.append(result)
            await self.events.publish(
                run_id=run.id,
                event="asset.completed",
                data=result,
            )
        await self.events.publish(
            run_id=run.id,
            event="asset.all_completed",
            data={"asset_count": len(results)},
        )
        await self._log_agent_completed(run, "asset_generation_agent", f"{len(results)} 个素材")
        return results

    async def _create_version(
        self,
        *,
        article: Article,
        title: str,
        outline: list[dict[str, Any]],
        content_markdown: str,
        asset_results: list[dict[str, Any]],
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
            content_json={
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


def _select_title(title_result: TitleResult) -> str:
    for candidate in title_result.candidates:
        if candidate.id == title_result.recommended_candidate_id:
            return candidate.title
    return title_result.candidates[0].title


def _hitl_mode(run: ArticleRun) -> str:
    if run.input_json.get("hitl_mode") == "required":
        return "required"
    return "auto"


def _preferred_asset_provider(run: ArticleRun) -> str:
    visual_preference = run.input_json.get("visual_preference")
    if not isinstance(visual_preference, list):
        return "svg"
    for provider in ("pexels", "svg", "mermaid", "iconify"):
        if provider in visual_preference:
            return provider
    return "svg"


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


def _append_assets_to_markdown(markdown: str, asset_results: list[dict[str, Any]]) -> str:
    if not asset_results:
        return markdown
    asset_lines = ["\n\n## 配图建议\n"]
    for asset in asset_results:
        asset_lines.append(
            f"![{asset['alt_text']}]({asset['storage_url']})\n\n{asset['caption']}\n"
        )
    return f"{markdown}{''.join(asset_lines)}"
