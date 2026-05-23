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
from app.models.assets import Asset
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
    assert payload["items"][0]["status"] == "generating"
    assert payload["items"][0]["latest_run_id"] == created["run_id"]
    assert payload["items"][0]["asset_count"] == 0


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
