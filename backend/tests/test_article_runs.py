import pytest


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
        "target_platform": "wechat_longform",
        "expected_length": 3000,
        "visual_preference": ["pexels", "mermaid", "iconify"],
    }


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
    assert detail["input"]["expected_length"] == 3000
    assert detail["selected_title"] is None
    assert detail["approved_outline"] is None

    events_response = await client.get(f"/api/articles/runs/{payload['run_id']}/events")
    assert events_response.status_code == 200
    assert events_response.headers["content-type"].startswith("text/event-stream")
    assert "event: run.created" in events_response.text
    assert f'"run_id": "{payload["run_id"]}"' in events_response.text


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
