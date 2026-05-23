import io
import zipfile

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.routes.article_runs import get_event_stream_sessionmaker
from app.core.config import get_settings
from app.core.db import get_session
from app.core.identifiers import new_prefixed_id
from app.main import create_app
from app.models import Base
from app.models.articles import Article, ArticleRun, ArticleVersion
from app.models.assets import Asset
from app.models.enums import ArticleStatus, ArticleVersionStatus, RunStatus
from app.models.users import User


async def register_and_get_csrf(client) -> str:
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "library@example.com",
            "password": "correct-horse-battery-staple",
            "display_name": "文章库用户",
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
    }


@pytest.mark.asyncio
async def test_article_library_lists_current_users_articles(client):
    csrf_token = await register_and_get_csrf(client)
    create_response = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": csrf_token},
    )
    assert create_response.status_code == 201
    created = create_response.json()

    response = await client.get("/api/articles")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == created["article_id"]
    assert payload["items"][0]["topic"] == "AI 如何改变个人知识管理"
    assert payload["items"][0]["status"] == "draft"
    assert payload["items"][0]["latest_run_id"] == created["run_id"]
    assert payload["items"][0]["latest_run_status"] == "created"
    assert payload["items"][0]["display_status"] == "待开始"
    assert payload["items"][0]["progress_percent"] == 5
    assert payload["items"][0]["action_kind"] == "view_progress"
    assert payload["items"][0]["asset_count"] == 0


@pytest.mark.asyncio
async def test_article_library_derives_action_from_latest_run_status():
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
        await register_and_get_csrf(async_client)
        await seed_article_with_run(
            testing_session,
            article_id="article_waiting_outline",
            run_id="run_waiting_outline",
            article_status=ArticleStatus.draft,
            run_status=RunStatus.waiting_outline,
        )
        await seed_article_with_run(
            testing_session,
            article_id="article_generating_body",
            run_id="run_generating_body",
            article_status=ArticleStatus.generating,
            run_status=RunStatus.generating_body,
        )
        await seed_article_with_run(
            testing_session,
            article_id="article_failed",
            run_id="run_failed",
            article_status=ArticleStatus.generating,
            run_status=RunStatus.failed,
        )
        response = await async_client.get("/api/articles?page_size=10")

    assert response.status_code == 200
    by_id = {item["id"]: item for item in response.json()["items"]}
    assert by_id["article_waiting_outline"]["latest_run_status"] == "waiting_outline"
    assert by_id["article_waiting_outline"]["display_status"] == "待定大纲"
    assert by_id["article_waiting_outline"]["progress_percent"] == 25
    assert by_id["article_waiting_outline"]["action_kind"] == "continue_outline"
    assert by_id["article_generating_body"]["display_status"] == "正文生成中"
    assert by_id["article_generating_body"]["progress_percent"] == 55
    assert by_id["article_generating_body"]["action_kind"] == "view_progress"
    assert by_id["article_failed"]["display_status"] == "生成失败"
    assert by_id["article_failed"]["progress_percent"] is None
    assert by_id["article_failed"]["action_kind"] == "view_failed"
    await engine.dispose()


@pytest.mark.asyncio
async def test_archived_article_is_hidden_from_default_library_list(client):
    csrf_token = await register_and_get_csrf(client)
    create_response = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": csrf_token},
    )
    assert create_response.status_code == 201
    created = create_response.json()

    archive_response = await client.post(
        f"/api/articles/{created['article_id']}/archive",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert archive_response.status_code == 200
    assert archive_response.json()["status"] == "archived"

    default_response = await client.get("/api/articles")
    archived_response = await client.get("/api/articles?status=archived")

    assert default_response.status_code == 200
    assert default_response.json()["total"] == 0
    assert archived_response.status_code == 200
    assert archived_response.json()["total"] == 1
    assert archived_response.json()["items"][0]["id"] == created["article_id"]


@pytest.mark.asyncio
async def test_article_assets_endpoint_returns_current_users_assets():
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
        csrf_token = await register_and_get_csrf(async_client)
        create_response = await async_client.post(
            "/api/articles/runs",
            json=create_run_payload(),
            headers={"X-CSRF-Token": csrf_token},
        )
        assert create_response.status_code == 201
        created = create_response.json()

        async with testing_session() as session:
            user = (
                await session.execute(select(User).where(User.email == "library@example.com"))
            ).scalar_one()
            session.add(
                Asset(
                    id=new_prefixed_id("asset"),
                    user_id=user.id,
                    article_id=created["article_id"],
                    run_id=created["run_id"],
                    provider="svg",
                    asset_type="svg",
                    title="知识管理行动闭环",
                    prompt="knowledge management loop",
                    source_url=None,
                    storage_url="/generated-assets/run_123/asset_slot_1.svg",
                    metadata_json={
                        "slot_id": "asset_slot_1",
                        "section_id": "section_1",
                        "target_block_id": "section_1_p1",
                        "paragraph_index": 1,
                        "placement_kind": "inline",
                        "match_score": 86,
                        "selected_reason": "候选素材与段落意图匹配。",
                        "alt_text": "AI 帮助知识管理形成行动闭环",
                        "caption": "AI 让知识管理从信息堆积转向行动闭环。",
                    },
                )
            )
            await session.commit()

        assets_response = await async_client.get(f"/api/articles/{created['article_id']}/assets")

    assert assets_response.status_code == 200
    payload = assets_response.json()
    assert payload[0]["provider"] == "svg"
    assert payload[0]["storage_url"] == "/generated-assets/run_123/asset_slot_1.svg"
    assert payload[0]["section_id"] == "section_1"
    assert payload[0]["target_block_id"] == "section_1_p1"
    assert payload[0]["paragraph_index"] == 1
    assert payload[0]["match_score"] == 86
    assert payload[0]["selected_reason"] == "候选素材与段落意图匹配。"
    assert payload[0]["metadata"]["slot_id"] == "asset_slot_1"
    await engine.dispose()


@pytest.mark.asyncio
async def test_article_asset_package_downloads_active_local_images_as_zip(tmp_path, monkeypatch):
    assets_dir = tmp_path / "generated-assets"
    run_dir = assets_dir / "run_123"
    run_dir.mkdir(parents=True)
    (run_dir / "asset_slot_1.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text>图一</text></svg>',
        encoding="utf-8",
    )
    (run_dir / "asset_slot_2.png").write_bytes(b"\x89PNG\r\n\x1a\nimage-two")
    monkeypatch.setenv("GENERATED_ASSETS_DIR", str(assets_dir))
    monkeypatch.setenv("GENERATED_ASSETS_URL_PATH", "/generated-assets")
    get_settings.cache_clear()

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
        csrf_token = await register_and_get_csrf(async_client)
        create_response = await async_client.post(
            "/api/articles/runs",
            json=create_run_payload(),
            headers={"X-CSRF-Token": csrf_token},
        )
        assert create_response.status_code == 201
        created = create_response.json()

        async with testing_session() as session:
            user = (
                await session.execute(select(User).where(User.email == "library@example.com"))
            ).scalar_one()
            session.add_all(
                [
                    Asset(
                        id=new_prefixed_id("asset"),
                        user_id=user.id,
                        article_id=created["article_id"],
                        run_id=created["run_id"],
                        provider="svg",
                        asset_type="svg",
                        title="知识管理行动闭环",
                        prompt="knowledge management loop",
                        source_url=None,
                        storage_url="/generated-assets/run_123/asset_slot_1.svg",
                        metadata_json={
                            "caption": "知识管理行动闭环",
                            "paragraph_index": 1,
                        },
                    ),
                    Asset(
                        id=new_prefixed_id("asset"),
                        user_id=user.id,
                        article_id=created["article_id"],
                        run_id=created["run_id"],
                        provider="mermaid",
                        asset_type="diagram",
                        title="流程图",
                        prompt="diagram",
                        source_url=None,
                        storage_url="/generated-assets/run_123/asset_slot_2.png",
                        metadata_json={
                            "caption": "流程图",
                            "paragraph_index": 2,
                        },
                    ),
                    Asset(
                        id=new_prefixed_id("asset"),
                        user_id=user.id,
                        article_id=created["article_id"],
                        run_id=created["run_id"],
                        provider="svg",
                        asset_type="svg",
                        title="已替换旧图",
                        prompt="old",
                        source_url=None,
                        storage_url="/generated-assets/run_123/old.svg",
                        metadata_json={"superseded_by_asset_id": "asset_new"},
                    ),
                ]
            )
            await session.commit()

        response = await async_client.get(f"/api/articles/{created['article_id']}/asset-package")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert "attachment" in response.headers["content-disposition"]
    assert ".zip" in response.headers["content-disposition"]
    package = zipfile.ZipFile(io.BytesIO(response.content))
    names = package.namelist()
    assert names == ["images/01-知识管理行动闭环.svg", "images/02-流程图.png"]
    assert package.read("images/01-知识管理行动闭环.svg").startswith(b"<svg")
    assert package.read("images/02-流程图.png").startswith(b"\x89PNG")
    await engine.dispose()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_article_version_save_creates_new_current_version():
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
        csrf_token = await register_and_get_csrf(async_client)
        article_id, version_id = await seed_completed_article(testing_session)

        response = await async_client.post(
            f"/api/articles/{article_id}/versions",
            json={
                "base_version_id": version_id,
                "title": "修改后的标题",
                "content_markdown": "# 修改后的标题\n\n修改后的正文",
                "content_json": {"type": "document", "markdown": "# 修改后的标题"},
                "save_reason": "manual_edit",
            },
            headers={"X-CSRF-Token": csrf_token},
        )
        detail_response = await async_client.get(f"/api/articles/{article_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["article_id"] == article_id
    assert payload["version_no"] == 2
    assert payload["status"] == "completed"
    assert payload["version_id"] != version_id
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["title"] == "修改后的标题"
    assert detail["current_version_id"] == payload["version_id"]
    assert detail["current_version"]["content_markdown"] == "# 修改后的标题\n\n修改后的正文"
    await engine.dispose()


@pytest.mark.asyncio
async def test_article_version_save_rejects_stale_base_version():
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
        csrf_token = await register_and_get_csrf(async_client)
        article_id, _ = await seed_completed_article(testing_session)

        response = await async_client.post(
            f"/api/articles/{article_id}/versions",
            json={
                "base_version_id": "version_stale",
                "content_markdown": "# 旧版本修改",
                "content_json": {"type": "document"},
                "save_reason": "manual_edit",
            },
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 409
    assert response.json()["code"] == "version_conflict"
    assert response.json()["current_version_id"].startswith("version_")
    await engine.dispose()


async def seed_completed_article(testing_session) -> tuple[str, str]:
    async with testing_session() as session:
        user = (
            await session.execute(select(User).where(User.email == "library@example.com"))
        ).scalar_one()
        article_id = new_prefixed_id("article")
        version_id = new_prefixed_id("version")
        article = Article(
            id=article_id,
            user_id=user.id,
            title="原始标题",
            topic="AI 如何改变个人知识管理",
            status=ArticleStatus.completed.value,
            current_version_id=version_id,
        )
        version = ArticleVersion(
            id=version_id,
            article_id=article_id,
            version_no=1,
            title="原始标题",
            outline_json=None,
            content_json={"type": "document", "markdown": "# 原始标题"},
            content_markdown="# 原始标题\n\n原始正文",
            status=ArticleVersionStatus.completed.value,
            created_by=user.id,
        )
        session.add_all([article, version])
        await session.commit()
        return article_id, version_id


async def seed_article_with_run(
    testing_session,
    *,
    article_id: str,
    run_id: str,
    article_status: ArticleStatus,
    run_status: RunStatus,
) -> None:
    async with testing_session() as session:
        user = (
            await session.execute(select(User).where(User.email == "library@example.com"))
        ).scalar_one()
        article = Article(
            id=article_id,
            user_id=user.id,
            title=f"{article_id} 标题",
            topic=f"{article_id} 选题",
            status=article_status.value,
            current_version_id=None,
        )
        run = ArticleRun(
            id=run_id,
            article_id=article_id,
            user_id=user.id,
            status=run_status.value,
            input_json={"topic": article.topic, "hitl_mode": "required"},
            state_json={},
        )
        session.add_all([article, run])
        await session.commit()
