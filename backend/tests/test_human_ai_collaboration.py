import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.deps import CurrentUser
from app.api.routes.article_runs import get_event_stream_sessionmaker
from app.core.config import Settings
from app.core.db import get_session
from app.core.identifiers import new_prefixed_id
from app.main import create_app
from app.models import Base
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.enums import (
    ArticleStatus,
    PlanCode,
    RunStatus,
    UserRole,
    UserStatus,
)
from app.models.events import RunEvent
from app.models.users import User
from app.services.article_runs import ArticleRunService
from app.services.auth import AuthService
from app.workflows.article_creation.runner import ArticleCreationRunner


async def register_and_get_csrf(client, *, email: str = "collab@example.com") -> str:
    response = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "display_name": "协作创作者",
        },
    )
    assert response.status_code == 201
    return response.json()["csrf_token"]


def create_run_payload() -> dict:
    return {
        "topic": "AI 如何改变个人知识管理",
        "audience": "中文自媒体读者",
        "tone": "专业但易懂",
        "target_platform": "wechat_longform",
        "expected_length": 3000,
        "visual_preference": ["pexels", "mermaid", "iconify"],
        "asset_plan_review": True,
    }


@pytest.mark.asyncio
async def test_runner_pauses_after_asset_plan_when_review_is_required(tmp_path) -> None:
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
            email="asset-review@example.com",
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
            input_json=create_run_payload(),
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
        events = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )

    assert run is not None
    assert run.status == RunStatus.waiting_asset_plan.value
    assert "body" in run.state_json
    assert "body_semantic_blocks" in run.state_json
    assert "asset_plan" in run.state_json
    assert run.state_json["asset_plan_review"]["status"] == "waiting"
    assert versions == []
    assert "asset.plan.created" in events
    assert "asset.plan.review_required" in events
    assert "asset.completed" not in events
    assert "run.completed" not in events
    await engine.dispose()


@pytest.mark.asyncio
async def test_resume_asset_plan_saves_adjustments_and_continues_generation(tmp_path) -> None:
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
            email="asset-resume@example.com",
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
            input_json=create_run_payload(),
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
        assert run is not None
        slot = run.state_json["asset_plan"]["slots"][0]
        slot["caption"] = "用户调整后的配图说明"
        slot["provider_preference"] = ["svg"]
        service = ArticleRunService(
            session=session,
            current_user=CurrentUser(
                id=user_id,
                email="asset-resume@example.com",
                role=UserRole.user.value,
                status=UserStatus.active.value,
                display_name="创作者",
                session_id="session_test",
                csrf_token_hash="csrf_test",
            ),
        )
        response = await service.resume_asset_plan(
            run_id,
            {
                "decision": "approve",
                "slots": [slot],
                "feedback": "只保留一张图，使用 SVG 兜底。",
            },
        )
        assert response.status == RunStatus.generating_assets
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
        events = list(
            (
                await session.execute(
                    select(RunEvent.event)
                    .where(RunEvent.run_id == run_id)
                    .order_by(RunEvent.sequence.asc())
                )
            ).scalars()
        )

    assert run is not None
    assert article is not None
    assert run.status == RunStatus.completed.value
    assert article.current_version_id == versions[0].id
    assert len(assets) == 1
    assert assets[0].metadata_json["caption"] == "用户调整后的配图说明"
    assert run.state_json["approved_asset_plan"]["slots"][0]["caption"] == "用户调整后的配图说明"
    assert "asset.plan.resumed" in events
    assert events[-1] == "run.completed"
    await engine.dispose()


@pytest.mark.asyncio
async def test_article_assistant_suggestion_can_be_applied_as_new_version(client):
    csrf_token = await register_and_get_csrf(client, email="admin@example.com")
    create_response = await client.post(
        "/api/articles/runs",
        json={**create_run_payload(), "asset_plan_review": False},
        headers={"X-CSRF-Token": csrf_token},
    )
    article_id = create_response.json()["article_id"]

    # Tests use the API stack, so seed a completed version directly through the DB-backed endpoint.
    response = await client.post(
        f"/api/articles/{article_id}/assistant-actions",
        json={
            "version_id": None,
            "action": "optimize",
            "selection": {
                "text": "真正稀缺的已经不是信息，而是把信息转化为行动的能力。",
                "block_ids": ["block_1"],
                "anchor_hash": "hash_1",
                "start_offset": 0,
                "end_offset": 24,
            },
            "instruction": "帮我优化这段内容，让表达更自然但不要改变事实",
            "tone": "professional",
            "output_mode": "suggestion",
        },
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 200
    suggestion = response.json()
    assert suggestion["suggestion_id"].startswith("assist_")
    assert suggestion["suggested_text"] != suggestion["original_text"]
    assert suggestion["patch"]["operation"] == "replace_selection"
    assert suggestion["status"] == "ready"

    apply_response = await client.post(
        f"/api/articles/{article_id}/assistant-actions/{suggestion['suggestion_id']}/apply",
        json={
            "base_version_id": suggestion["version_id"],
            "content_markdown": "# 新版本\n\n这是接受 AI 建议后的正文。",
            "content_json": {"type": "doc", "content": []},
        },
        headers={"X-CSRF-Token": csrf_token},
    )

    assert apply_response.status_code == 200
    applied = apply_response.json()
    assert applied["version_id"].startswith("version_")
    assert applied["version_no"] == 1
    detail_response = await client.get(f"/api/articles/{article_id}")
    assert detail_response.json()["current_version_id"] == applied["version_id"]


@pytest.mark.asyncio
async def test_asset_revision_replaces_assets_and_blocks_stock_image_edit():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    app = create_app()

    async def override_get_session():
        async with testing_session() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_event_stream_sessionmaker] = lambda: testing_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as async_client:
        csrf_token = await register_and_get_csrf(
            async_client,
            email="asset-revision@example.com",
        )
        create_response = await async_client.post(
            "/api/articles/runs",
            json={**create_run_payload(), "asset_plan_review": False},
            headers={"X-CSRF-Token": csrf_token},
        )
        created = create_response.json()

        async with testing_session() as session:
            user = (
                await session.execute(
                    select(User).where(User.email == "asset-revision@example.com")
                )
            ).scalar_one()
            asset = Asset(
                id=new_prefixed_id("asset"),
                user_id=user.id,
                article_id=created["article_id"],
                run_id=created["run_id"],
                provider="pexels",
                asset_type="image",
                title="原始图库图片",
                prompt="original stock image",
                storage_url="/generated-assets/run_test/asset_original.jpg",
                metadata_json={
                    "section_id": "section_1",
                    "target_block_id": "section_1_p1",
                    "paragraph_index": 1,
                    "caption": "原始图库图片",
                },
            )
            session.add(asset)
            await session.commit()
            asset_id = asset.id

        revise_response = await async_client.post(
            f"/api/assets/{asset_id}/revise",
            json={
                "article_id": created["article_id"],
                "version_id": None,
                "action": "replace_search",
                "instruction": "换成更真实的办公场景",
                "provider_preference": ["svg"],
                "target_block_id": "section_1_p1",
                "aspect_ratio": "16:9",
            },
            headers={"X-CSRF-Token": csrf_token},
        )
        assert revise_response.status_code == 200
        revision = revise_response.json()
        assert revision["asset_revision_id"].startswith("assetrev_")
        assert revision["asset_id"] != asset_id
        assert revision["metadata"]["revision"]["source_asset_id"] == asset_id
        assert revision["metadata"]["revision"]["revision_action"] == "replace_search"

        edit_response = await async_client.post(
            f"/api/assets/{asset_id}/revise",
            json={
                "article_id": created["article_id"],
                "version_id": None,
                "action": "edit_image",
                "instruction": "把图里的背景改成办公室",
            },
            headers={"X-CSRF-Token": csrf_token},
        )
        assert edit_response.status_code == 403
        assert edit_response.json()["code"] == "asset_revision_license_restricted"

    await engine.dispose()
