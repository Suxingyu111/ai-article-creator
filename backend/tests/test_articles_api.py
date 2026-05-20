import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.routes.article_runs import get_event_stream_sessionmaker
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
