from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.routes.article_runs import get_event_stream_sessionmaker
from app.core.config import Settings
from app.core.db import get_session
from app.core.identifiers import new_prefixed_id
from app.main import create_app
from app.models import Base
from app.models.articles import Article, ArticleRun
from app.models.enums import ArticleStatus, RunStatus, UserRole, UserStatus
from app.models.events import RunEvent
from app.models.observability import AgentExecutionLog
from app.models.users import User
from app.services.run_events import RunEventPublisher


async def _create_engine_and_sessionmaker():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _seed_run(session: AsyncSession) -> ArticleRun:
    user = User(
        id=new_prefixed_id("user"),
        email=f"{new_prefixed_id('email')}@example.com",
        password_hash="test",
        display_name="创作者",
        role=UserRole.user.value,
        status=UserStatus.active.value,
    )
    article = Article(
        id=new_prefixed_id("article"),
        user_id=user.id,
        topic="AI 如何改变个人知识管理",
        status=ArticleStatus.generating.value,
    )
    run = ArticleRun(
        id=new_prefixed_id("run"),
        article_id=article.id,
        user_id=user.id,
        status=RunStatus.running.value,
        input_json={"topic": article.topic, "api_key": "sk-should-not-leak"},
        state_json={},
    )
    session.add_all([user, article, run])
    await session.commit()
    return run


@pytest.mark.asyncio
async def test_agent_execution_logger_records_one_success_log_with_sanitized_payload():
    from app.services.agent_execution_logs import AgentExecutionLogger

    engine, testing_session = await _create_engine_and_sessionmaker()
    async with testing_session() as session:
        run = await _seed_run(session)
        logger = AgentExecutionLogger(
            session=session,
            sessionmaker=testing_session,
            events=RunEventPublisher(session=session),
            settings=Settings(
                agent_execution_log_payload_enabled=True,
                agent_execution_log_prompt_enabled=True,
            ),
        )

        async with logger.observe_agent(
            run=run,
            agent_name="title_agent",
            node_name="title_agent",
            model="deepseek-chat",
            provider="deepseek",
            prompt_version="title_agent_v1",
            prompt="请生成标题，Authorization: Bearer secret-token",
            input_data={"topic": "AI 如何改变个人知识管理", "secret": "hidden"},
            metadata={"schema_name": "TitleResult", "temperature": 0.4},
        ) as execution:
            execution.set_output(
                output_summary="AI 如何重塑个人知识管理",
                output_data={"title": "AI 如何重塑个人知识管理", "token": "hidden"},
            )

        logs = (
            await session.execute(
                select(AgentExecutionLog).where(AgentExecutionLog.run_id == run.id)
            )
        ).scalars().all()
        events = (
            await session.execute(select(RunEvent).where(RunEvent.run_id == run.id))
        ).scalars().all()

    assert len(logs) == 1
    log = logs[0]
    assert log.status == "SUCCESS"
    assert log.agent_name == "title_agent"
    assert log.attempt == 1
    assert log.start_time is not None
    assert log.end_time is not None
    assert log.duration_ms is not None
    assert log.duration_ms >= 0
    assert log.prompt_version == "title_agent_v1"
    assert log.prompt_hash
    assert "secret-token" not in log.prompt
    assert log.input_data["secret"] == "[REDACTED]"
    assert log.output_data["token"] == "[REDACTED]"
    assert log.metadata_json["schema_name"] == "TitleResult"
    assert [event.event for event in events] == ["agent.started", "agent.completed"]
    assert events[1].data_json["log_id"] == log.id
    assert events[1].data_json["duration_ms"] == log.duration_ms
    await engine.dispose()


@pytest.mark.asyncio
async def test_agent_execution_logger_persists_failed_log_after_main_session_rollback():
    from app.services.agent_execution_logs import AgentExecutionLogger

    engine, testing_session = await _create_engine_and_sessionmaker()
    async with testing_session() as session:
        run = await _seed_run(session)
        logger = AgentExecutionLogger(
            session=session,
            sessionmaker=testing_session,
            events=RunEventPublisher(session=session),
        )
        run_id = run.id

        with pytest.raises(RuntimeError, match="model timeout"):
            async with logger.observe_agent(
                run=run,
                agent_name="body_agent",
                node_name="body_agent",
                model="deepseek-reasoner",
                input_data={"topic": run.input_json["topic"]},
            ):
                raise RuntimeError("model timeout Authorization: Bearer leaked")
        await session.rollback()

    async with testing_session() as verify_session:
        log = (
            await verify_session.execute(
                select(AgentExecutionLog).where(AgentExecutionLog.run_id == run_id)
            )
        ).scalar_one()

    assert log.status == "FAILED"
    assert log.agent_name == "body_agent"
    assert log.duration_ms is not None
    assert log.error_code == "agent_execution_failed"
    assert "leaked" not in log.error_message
    await engine.dispose()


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
async def test_run_agent_logs_api_returns_owned_run_summary_and_hides_payload_by_default():
    engine, testing_session = await _create_engine_and_sessionmaker()
    app = create_app()

    async def override_get_session():
        async with testing_session() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_event_stream_sessionmaker] = lambda: testing_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        auth = await _register(client, "owner@example.com")
        user_id = auth["user"]["id"]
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
                        start_time=datetime(2026, 5, 22, 10, 0, tzinfo=UTC),
                        end_time=datetime(2026, 5, 22, 10, 0, 2, tzinfo=UTC),
                        duration_ms=2000,
                        model="deepseek-chat",
                        provider="deepseek",
                        prompt_version="title_agent_v1",
                        prompt_hash="sha256:test",
                        prompt="internal prompt",
                        input_summary="AI 如何改变个人知识管理",
                        output_summary="推荐标题",
                        input_data={"secret": "[REDACTED]"},
                        output_data={"title": "推荐标题"},
                        metadata_json={"schema_name": "TitleResult"},
                    ),
                ]
            )
            await session.commit()

        response = await client.get(f"/api/articles/runs/{run_id}/agent-logs")

        assert response.status_code == 200
        payload = response.json()
        assert payload["run_id"] == run_id
        assert payload["summary"]["total_agents"] == 1
        assert payload["summary"]["success_count"] == 1
        assert payload["summary"]["failed_count"] == 0
        assert payload["summary"]["total_duration_ms"] == 2000
        assert payload["summary"]["slowest_agent"] == "title_agent"
        assert payload["items"][0]["agent_name"] == "title_agent"
        assert payload["items"][0]["duration_ms"] == 2000
        assert "prompt" not in payload["items"][0]
        assert "input_data" not in payload["items"][0]
        assert "output_data" not in payload["items"][0]

    await engine.dispose()
