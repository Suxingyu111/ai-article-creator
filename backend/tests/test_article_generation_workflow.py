import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.identifiers import new_prefixed_id
from app.models import Base
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.enums import (
    ArticleStatus,
    ArticleVersionStatus,
    PlanCode,
    RunStatus,
    UserRole,
    UserStatus,
)
from app.models.events import RunEvent
from app.models.observability import AgentExecutionLog
from app.models.users import User
from app.services.auth import AuthService
from app.workflows.article_creation.runner import ArticleCreationRunner


class _RepairableStructuredAI:
    def __init__(self) -> None:
        self.calls = 0

    async def complete_json(self, **_: object) -> dict[str, object]:
        self.calls += 1
        if self.calls == 1:
            return {"title": "AI 写作正在改变内容生产"}
        return {
            "brief": {
                "topic": "AI 写作",
                "audience": "中文自媒体读者",
                "angle": "从工具使用到创作流程升级",
                "tone": "专业但易懂",
            },
            "candidates": [
                {
                    "id": "title_1",
                    "title": "AI 写作正在改变内容生产",
                    "style": "观点型",
                    "reason": "直接呈现变化趋势，适合长文展开。",
                    "attraction_score": 88,
                    "relevance_score": 92,
                }
            ],
            "recommended_candidate_id": "title_1",
        }

@pytest.mark.asyncio
async def test_article_creation_runner_auto_mode_completes_article_without_hitl_pauses(
    tmp_path,
) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")

    async with testing_session() as session:
        user = User(
            id=user_id,
            email="workflow@example.com",
            password_hash="test",
            display_name="创作者",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="AI 如何改变个人知识管理",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.created.value,
            input_json={
                "topic": article.topic,
                "audience": "中文自媒体读者",
                "tone": "专业但易懂",
                "target_platform": "wechat_longform",
                "expected_length": 3000,
                "visual_preference": ["pexels", "mermaid", "iconify"],
            },
            state_json={},
        )
        session.add_all([user, article, run])
        await session.flush()
        await AuthService(session=session, settings=Settings()).initialize_plan(
            user_id=user_id,
            plan=PlanCode.free.value,
        )
        await session.commit()

    async with testing_session() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(
                environment="test",
                deepseek_api_key=None,
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
        )
        await runner.run(run_id)

    async with testing_session() as session:
        run = await session.get(ArticleRun, run_id)
        article = await session.get(Article, article_id)
        versions = (
            await session.execute(
                select(ArticleVersion).where(ArticleVersion.article_id == article_id)
            )
        ).scalars().all()
        assets = (
            await session.execute(select(Asset).where(Asset.run_id == run_id))
        ).scalars().all()
        event_names = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )
        agent_logs = (
            await session.execute(
                select(AgentExecutionLog)
                .where(AgentExecutionLog.run_id == run_id)
                .order_by(AgentExecutionLog.start_time.asc())
            )
        ).scalars().all()

    assert run is not None
    assert article is not None
    assert run.status == RunStatus.completed.value
    assert article.status == ArticleStatus.completed.value
    assert article.current_version_id == versions[0].id
    assert run.selected_title
    assert run.approved_outline_json
    assert versions[0].status == ArticleVersionStatus.completed.value
    assert versions[0].title == run.selected_title
    assert "AI 如何改变个人知识管理" in versions[0].content_markdown
    assert "## 配图建议" not in versions[0].content_markdown
    assert "<!-- asset-slot:" in versions[0].content_markdown
    assert assets
    assert list((tmp_path / run_id).glob("*.svg"))
    assert assets[0].metadata_json["target_block_id"].startswith("section_")
    assert assets[0].metadata_json["paragraph_index"] == 1
    assert assets[0].metadata_json["match_score"] >= 70
    assert "title_result" in run.state_json
    first_title = run.state_json["title_result"]["candidates"][0]
    assert first_title["pain_point"]
    assert first_title["suspense_hook"]
    assert first_title["promise"]
    assert first_title["clickbait_risk"] == "low"
    assert "editorial_brief" in run.state_json
    assert "reader_journey_plan" in run.state_json
    agent_audit = run.state_json["agent_audit"]
    for agent_name, schema_name, provider in [
        ("title_agent", "TitleResult", "deepseek"),
        ("outline_agent", "OutlineResult", "deepseek"),
        ("body_agent", "BodyResult", "deepseek"),
        ("asset_analysis_agent", "VisualAssetPlan", "deepseek"),
        ("asset_generation_agent", "AssetPlacementResult[]", "orchestrator"),
    ]:
        assert agent_audit[agent_name]["agent_name"] == agent_name
        assert agent_audit[agent_name]["prompt_version"].endswith("_v1")
        assert agent_audit[agent_name]["prompt_hash"].startswith("sha256:")
        assert agent_audit[agent_name]["schema_name"] == schema_name
        assert agent_audit[agent_name]["schema_version"] == "v1"
        assert agent_audit[agent_name]["provider"] == provider
    assert "title_quality_report" in run.state_json
    assert "outline_result" in run.state_json
    first_outline_section = run.state_json["outline_result"]["outline"][0]
    assert first_outline_section["pacing"]
    assert first_outline_section["reader_emotion"]
    assert first_outline_section["example_seed"]
    assert first_outline_section["fact_need"]
    assert first_outline_section["image_role"]
    assert "outline_quality_report" in run.state_json
    assert "body" in run.state_json
    assert "body_quality_report" in run.state_json
    assert "claim_ledger" in run.state_json
    assert "body_semantic_blocks" in run.state_json
    assert "visual_narrative_report" in run.state_json
    assert "final_editorial_quality_report" in run.state_json
    assert "asset_placements" in run.state_json
    assert "asset_results" in run.state_json
    assert assets[0].metadata_json["quality_gate"]["vision"]["passed"] is True
    assert run.state_json["asset_plan"]["slots"][0]["provider_preference"][0] == "pexels"
    assert "svg" not in run.state_json["asset_plan"]["slots"][0]["provider_preference"]
    assert run.state_json["asset_plan"]["slots"][0]["svg_allowed"] is False
    assert "run.started" in event_names
    assert "editorial.brief.created" in event_names
    assert "title.candidates.created" in event_names
    assert "editorial.title.checked" in event_names
    assert "outline.created" in event_names
    assert "editorial.outline.checked" in event_names
    assert "body.delta" in event_names
    assert "editorial.body.section.checked" in event_names
    assert "editorial.claims.created" in event_names
    assert "editorial.claims.checked" in event_names
    assert "asset.semantic_blocks.created" in event_names
    assert "editorial.visual.plan.checked" in event_names
    assert "asset.candidates.created" in event_names
    assert "asset.candidates.scored" in event_names
    assert "asset.vision.checked" in event_names
    assert "asset.completed" in event_names
    assert "asset.placement.completed" in event_names
    assert "editorial.final.checked" in event_names
    assert "run.completed" == event_names[-1]
    assert "hitl.required" not in event_names
    assert [log.agent_name for log in agent_logs] == [
        "title_agent",
        "outline_agent",
        "body_agent",
        "asset_analysis_agent",
        "asset_generation_agent",
    ]
    assert {log.status for log in agent_logs} == {"SUCCESS"}
    assert all(log.start_time is not None for log in agent_logs)
    assert all(log.end_time is not None for log in agent_logs)
    assert all(log.duration_ms is not None for log in agent_logs)
    assert all(log.prompt_hash and log.prompt_hash.startswith("sha256:") for log in agent_logs)
    assert all(log.attempt == 1 for log in agent_logs)

    await engine.dispose()


@pytest.mark.asyncio
async def test_article_creation_runner_persists_selected_style_in_brief_and_version(
    tmp_path,
) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")

    async with testing_session() as session:
        user = User(
            id=user_id,
            email="workflow-style@example.com",
            password_hash="test",
            display_name="创作者",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="AI 如何改变个人知识管理",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.created.value,
            input_json={
                "topic": article.topic,
                "audience": "中文自媒体读者",
                "tone": None,
                "article_style": "practical_guide",
                "target_platform": "wechat_longform",
                "expected_length": 3000,
                "visual_preference": ["mermaid", "svg"],
            },
            state_json={},
        )
        session.add_all([user, article, run])
        await session.flush()
        await AuthService(session=session, settings=Settings()).initialize_plan(
            user_id=user_id,
            plan=PlanCode.free.value,
        )
        await session.commit()

    async with testing_session() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(
                environment="test",
                deepseek_api_key=None,
                generated_assets_dir=str(tmp_path),
                generated_assets_url_path="/generated-assets",
            ),
        )
        await runner.run(run_id)

    async with testing_session() as session:
        run = await session.get(ArticleRun, run_id)
        versions = (
            await session.execute(
                select(ArticleVersion).where(ArticleVersion.article_id == article_id)
            )
        ).scalars().all()
        assets = (
            await session.execute(select(Asset).where(Asset.run_id == run_id))
        ).scalars().all()
        event_names = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )

    assert run is not None
    assert run.status == RunStatus.completed.value
    assert run.input_json["style_profile_snapshot"]["id"] == "practical_guide"
    assert run.state_json["editorial_brief"]["article_style"] == "practical_guide"
    assert run.state_json["editorial_brief"]["style_label"] == "实用方法型"
    assert run.state_json["title_result"]["candidates"][0]["style"] in {
        "实用方法型",
        "实用步骤型",
        "痛点方法型",
    }
    assert run.state_json["asset_plan"]["slots"][0]["style_preset"] == "实用方法型"
    assert assets
    assert assets[0].metadata_json["slot"]["style_preset"] == "实用方法型"
    assert versions[0].content_json["editorial_style"]["id"] == "practical_guide"
    assert versions[0].content_json["editorial_style"]["label"] == "实用方法型"
    assert "editorial.style.resolved" in event_names

    await engine.dispose()


@pytest.mark.asyncio
async def test_article_creation_runner_required_hitl_mode_pauses_for_title() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")

    async with testing_session() as session:
        user = User(
            id=user_id,
            email="workflow-hitl@example.com",
            password_hash="test",
            display_name="创作者",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="AI 如何改变个人知识管理",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.created.value,
            input_json={
                "topic": article.topic,
                "audience": "中文自媒体读者",
                "tone": "专业但易懂",
                "target_platform": "wechat_longform",
                "expected_length": 3000,
                "visual_preference": ["pexels", "mermaid", "iconify"],
                "hitl_mode": "required",
            },
            state_json={},
        )
        session.add_all([user, article, run])
        await session.commit()

    async with testing_session() as session:
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(environment="test", deepseek_api_key=None),
        )
        await runner.run(run_id)

    async with testing_session() as session:
        run = await session.get(ArticleRun, run_id)
        assert run is not None
        event_names = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )

    assert run.status == RunStatus.waiting_title.value
    assert "title_result" in run.state_json
    assert run.selected_title is None
    assert run.approved_outline_json is None
    assert "title.candidates.created" in event_names
    assert "hitl.required" in event_names
    assert "outline.created" not in event_names
    assert "body.delta" not in event_names

    await engine.dispose()


@pytest.mark.asyncio
async def test_title_agent_retries_when_model_json_does_not_match_schema() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    user_id = new_prefixed_id("user")
    article_id = new_prefixed_id("article")
    run_id = new_prefixed_id("run")

    async with testing_session() as session:
        user = User(
            id=user_id,
            email="schema-retry@example.com",
            password_hash="test",
            display_name="创作者",
            role=UserRole.user.value,
            status=UserStatus.active.value,
        )
        article = Article(
            id=article_id,
            user_id=user_id,
            topic="AI 写作",
            status=ArticleStatus.generating.value,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user_id,
            status=RunStatus.created.value,
            input_json={
                "topic": article.topic,
                "audience": "中文自媒体读者",
                "tone": "专业但易懂",
            },
            state_json={},
        )
        session.add_all([user, article, run])
        await session.commit()

    async with testing_session() as session:
        run = await session.get(ArticleRun, run_id)
        assert run is not None
        runner = ArticleCreationRunner(
            session=session,
            settings=Settings(
                environment="test",
                deepseek_api_key=None,
                ai_semantic_max_retries=1,
            ),
        )
        fake_ai = _RepairableStructuredAI()
        runner.ai = fake_ai  # type: ignore[assignment]

        result = await runner._generate_title(run)

    assert fake_ai.calls == 2
    assert result.candidates[0].title == "AI 写作正在改变内容生产"

    await engine.dispose()
