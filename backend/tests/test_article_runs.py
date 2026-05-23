import pytest
from fastapi import BackgroundTasks
from fastapi.routing import APIRoute
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.core.identifiers import new_prefixed_id
from app.main import create_app
from app.models import Base
from app.models.articles import Article, ArticleRun
from app.models.enums import ArticleStatus, RunStatus, UserRole, UserStatus
from app.models.events import RunEvent
from app.models.users import User
from app.services.article_runs import ArticleRunService


async def register_and_get_csrf(client) -> str:
    response = await client.post(
        "/api/auth/register",
        json={
            "email": "runner@example.com",
            "password": "correct-horse-battery-staple",
            "display_name": "创作者",
        },
    )
    assert response.status_code == 201
    return response.json()["csrf_token"]


def create_run_payload() -> dict:
    return {
        "topic": "AI 如何改变个人知识管理",
        "audience": "中文自媒体读者",
        "tone": "专业但易懂",
        "article_style": "default",
        "target_platform": "wechat_longform",
        "expected_length": 3000,
        "visual_preference": ["pexels", "mermaid", "iconify"],
    }


def _collect_dependency_names(dependant) -> set[str]:
    names = set()
    for dependency in dependant.dependencies:
        if dependency.call is not None:
            names.add(dependency.call.__name__)
        names.update(_collect_dependency_names(dependency))
    return names


def test_events_stream_does_not_hold_request_scoped_db_session() -> None:
    app = create_app()
    route = next(
        route
        for route in app.routes
        if isinstance(route, APIRoute) and route.path == "/api/articles/runs/{run_id}/events"
    )

    dependency_names = _collect_dependency_names(route.dependant)

    assert "get_db_session" not in dependency_names
    assert "get_session" not in dependency_names
    assert "get_article_run_service" not in dependency_names


@pytest.mark.asyncio
async def test_create_article_run_persists_run_and_emits_initial_event(client):
    csrf_token = await register_and_get_csrf(client)
    response = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["run_id"].startswith("run_")
    assert payload["article_id"].startswith("article_")
    assert payload["status"] == "created"
    assert payload["events_url"] == f"/api/articles/runs/{payload['run_id']}/events"

    detail_response = await client.get(f"/api/articles/runs/{payload['run_id']}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["run_id"] == payload["run_id"]
    assert detail["article_id"] == payload["article_id"]
    assert detail["topic"] == "AI 如何改变个人知识管理"
    assert detail["status"] == "created"
    assert detail["input"]["article_style"] == "default"
    assert detail["input"]["style_source"] == "default"
    assert detail["input"]["style_profile_snapshot"]["id"] == "default"
    assert detail["input"]["style_profile_snapshot"]["version"] == "style_v1"
    assert detail["input"]["expected_length"] == 3000
    assert detail["selected_title"] is None
    assert detail["approved_outline"] is None

    events_response = await client.get(f"/api/articles/runs/{payload['run_id']}/events")
    assert events_response.status_code == 200
    assert events_response.headers["content-type"].startswith("text/event-stream")
    assert "event: run.created" in events_response.text
    assert "event: editorial.style.resolved" in events_response.text
    assert f'"run_id": "{payload["run_id"]}"' in events_response.text


@pytest.mark.asyncio
async def test_create_article_run_accepts_selected_article_style(client):
    csrf_token = await register_and_get_csrf(client)
    payload = {
        **create_run_payload(),
        "article_style": "practical_guide",
        "tone": None,
    }

    response = await client.post(
        "/api/articles/runs",
        json=payload,
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 201
    run_id = response.json()["run_id"]

    detail_response = await client.get(f"/api/articles/runs/{run_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["input"]["article_style"] == "practical_guide"
    assert detail["input"]["style_source"] == "user_selected"
    assert detail["input"]["style_profile_snapshot"]["label"] == "实用方法型"


@pytest.mark.asyncio
async def test_create_article_run_rejects_vip_only_visual_provider_for_free_user(client):
    csrf_token = await register_and_get_csrf(client)
    payload = {
        **create_run_payload(),
        "visual_preference": ["pexels", "unsplash", "svg"],
    }

    response = await client.post(
        "/api/articles/runs",
        json=payload,
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "feature_forbidden"
    assert response.json()["provider"] == "unsplash"


@pytest.mark.asyncio
async def test_create_article_run_rejects_unknown_article_style(client):
    csrf_token = await register_and_get_csrf(client)
    payload = {
        **create_run_payload(),
        "article_style": "unknown_style",
    }

    response = await client.post(
        "/api/articles/runs",
        json=payload,
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_cancel_article_run_changes_status_idempotently(client):
    csrf_token = await register_and_get_csrf(client)
    create_response = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": csrf_token},
    )
    run_id = create_response.json()["run_id"]

    cancel_response = await client.post(
        f"/api/articles/runs/{run_id}/cancel",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "cancelled"

    second_cancel_response = await client.post(
        f"/api/articles/runs/{run_id}/cancel",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert second_cancel_response.status_code == 200
    assert second_cancel_response.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_resume_title_rejects_runs_that_are_not_waiting_for_title(client):
    csrf_token = await register_and_get_csrf(client)
    create_response = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": csrf_token},
    )
    run_id = create_response.json()["run_id"]

    response = await client.post(
        f"/api/articles/runs/{run_id}/resume-title",
        json={
            "selected_title": "AI 如何重塑个人知识管理",
            "source_candidate_id": "title_3",
            "user_edited": True,
            "feedback": "希望更强调行动价值",
        },
        headers={"X-CSRF-Token": csrf_token},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_run_state"


@pytest.mark.asyncio
async def test_local_dispatch_schedules_generation_as_background_task(monkeypatch):
    monkeypatch.setenv("ARTICLE_GENERATION_DISPATCH_MODE", "local")
    get_settings.cache_clear()
    dispatched_runs: list[tuple[str, str]] = []

    async def fake_generate_article_run(ctx: dict, run_id: str) -> None:
        dispatched_runs.append((ctx["settings"].article_generation_dispatch_mode, run_id))

    monkeypatch.setattr(
        "app.services.article_runs.generate_article_run",
        fake_generate_article_run,
    )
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
            email="local-dispatch@example.com",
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
            status=RunStatus.running.value,
            input_json=create_run_payload(),
            state_json={},
        )
        session.add_all([user, article, run])
        await session.flush()

        service = ArticleRunService(
            session=session,
            current_user=CurrentUser(
                id=user_id,
                email=user.email,
                role=UserRole.user.value,
                status=UserStatus.active.value,
                display_name=user.display_name,
                session_id="session_test",
                csrf_token_hash="csrf_test",
            ),
        )
        background_tasks = BackgroundTasks()

        await service._dispatch_generation(run, background_tasks=background_tasks)

        queued_event = (
            await session.execute(
                select(RunEvent).where(
                    RunEvent.run_id == run_id,
                    RunEvent.event == "run.queued",
                )
            )
        ).scalar_one()

    assert queued_event.data_json["job_id"].startswith(f"local-article-run:{run_id}:running:")
    assert dispatched_runs == []

    await background_tasks()

    assert dispatched_runs == [("local", run_id)]
    await engine.dispose()
    get_settings.cache_clear()
