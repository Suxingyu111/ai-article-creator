from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.routes.article_runs import get_event_stream_sessionmaker
from app.core.db import get_session
from app.core.identifiers import new_prefixed_id
from app.main import create_app
from app.models import Base
from app.models.articles import Article, ArticleRun
from app.models.enums import ArticleStatus, RunStatus
from app.models.observability import AgentExecutionLog


class FakeMetricsCache:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.get_calls = 0
        self.set_calls = 0

    async def get(self, key: str) -> str | None:
        self.get_calls += 1
        return self.values.get(key)

    async def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        self.set_calls += 1
        self.values[key] = value
        self.ttls[key] = ttl_seconds

    async def ttl(self, key: str) -> int | None:
        return self.ttls.get(key)


async def _register(client: AsyncClient, email: str) -> dict:
    response = await client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "display_name": "测试用户",
        },
    )
    assert response.status_code == 201
    return response.json()


@pytest.mark.asyncio
async def test_admin_agent_metrics_aggregates_logs_and_uses_redis_cache():
    from app.api.routes.admin import get_agent_metrics_cache

    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    testing_session = async_sessionmaker(engine, expire_on_commit=False)
    app = create_app()
    fake_cache = FakeMetricsCache()

    async def override_get_session():
        async with testing_session() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_event_stream_sessionmaker] = lambda: testing_session
    app.dependency_overrides[get_agent_metrics_cache] = lambda: fake_cache

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        regular = await _register(client, "regular-metrics@example.com")
        forbidden = await client.get("/api/admin/agent-metrics")
        assert forbidden.status_code == 403

        await client.post("/api/auth/logout", headers={"X-CSRF-Token": regular["csrf_token"]})
        admin = await _register(client, "admin@example.com")
        user_id = admin["user"]["id"]
        now = datetime(2026, 5, 22, 10, 0, tzinfo=UTC)
        run_id = new_prefixed_id("run")
        article_id = new_prefixed_id("article")
        async with testing_session() as session:
            session.add_all(
                [
                    Article(
                        id=article_id,
                        user_id=user_id,
                        topic="AI 如何改变个人知识管理",
                        status=ArticleStatus.generating.value,
                    ),
                    ArticleRun(
                        id=run_id,
                        article_id=article_id,
                        user_id=user_id,
                        status=RunStatus.running.value,
                        input_json={"topic": "AI 如何改变个人知识管理"},
                        state_json={},
                    ),
                    AgentExecutionLog(
                        id=new_prefixed_id("aglog"),
                        run_id=run_id,
                        user_id=user_id,
                        agent_name="title_agent",
                        node_name="title_agent",
                        attempt=1,
                        status="SUCCESS",
                        start_time=now,
                        end_time=now + timedelta(seconds=2),
                        duration_ms=2000,
                        prompt_tokens=100,
                        completion_tokens=40,
                        cost_usd="0.001000",
                    ),
                    AgentExecutionLog(
                        id=new_prefixed_id("aglog"),
                        run_id=run_id,
                        user_id=user_id,
                        agent_name="body_agent",
                        node_name="body_agent",
                        attempt=1,
                        status="FAILED",
                        start_time=now + timedelta(seconds=3),
                        end_time=now + timedelta(seconds=8),
                        duration_ms=5000,
                        error_code="model_timeout",
                        prompt_tokens=300,
                        completion_tokens=0,
                        cost_usd="0.002000",
                    ),
                ]
            )
            await session.commit()

        query = (
            "/api/admin/agent-metrics"
            "?from=2026-05-22T09:00:00Z&to=2026-05-22T11:00:00Z"
        )
        first = await client.get(query)
        second = await client.get(query)

        assert first.status_code == 200
        payload = first.json()
        assert payload["window"]["cache_hit"] is False
        assert payload["window"]["cache_ttl_seconds"] == 3600
        assert payload["overall"]["execution_count"] == 2
        assert payload["overall"]["success_count"] == 1
        assert payload["overall"]["failed_count"] == 1
        assert payload["overall"]["success_rate"] == 0.5
        assert payload["overall"]["avg_duration_ms"] == 3500
        assert payload["overall"]["prompt_tokens"] == 400
        assert payload["overall"]["completion_tokens"] == 40
        assert payload["overall"]["cost_usd"] == "0.003000"
        assert {item["agent_name"] for item in payload["by_agent"]} == {
            "title_agent",
            "body_agent",
        }
        assert payload["errors"] == [
            {"agent_name": "body_agent", "error_code": "model_timeout", "count": 1}
        ]
        assert second.status_code == 200
        assert second.json()["window"]["cache_hit"] is True
        assert fake_cache.get_calls == 2
        assert fake_cache.set_calls == 1

    await engine.dispose()
