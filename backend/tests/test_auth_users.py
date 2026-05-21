import pytest


async def register(
    client,
    *,
    email: str = "creator@example.com",
    password: str = "correct-horse-battery-staple",
    display_name: str = "内容创作者",
) -> dict:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert response.status_code == 201
    return response.json()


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
async def test_register_creates_session_free_plan_and_quota(client):
    payload = await register(client)

    assert payload["authenticated"] is True
    assert payload["user"]["email"] == "creator@example.com"
    assert payload["user"]["role"] == "user"
    assert payload["subscription"]["plan"] == "free"
    assert "article_generation" in payload["quotas"]
    assert payload["quotas"]["article_generation"]["remaining_value"] > 0
    assert payload["csrf_token"]
    assert "aiac_session" in client.cookies

    session_response = await client.get("/api/auth/session")
    assert session_response.status_code == 200
    assert session_response.json()["authenticated"] is True


@pytest.mark.asyncio
async def test_session_status_restores_csrf_token_for_authenticated_session(client):
    await register(client, email="restore-csrf@example.com")

    session_response = await client.get("/api/auth/session")

    assert session_response.status_code == 200
    session_payload = session_response.json()
    assert session_payload["authenticated"] is True
    assert session_payload["csrf_token"]

    created = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": session_payload["csrf_token"]},
    )
    assert created.status_code == 201


@pytest.mark.asyncio
async def test_login_rejects_bad_password_without_revealing_account_existence(client):
    auth_payload = await register(client)
    await client.post("/api/auth/logout", headers={"X-CSRF-Token": auth_payload["csrf_token"]})

    response = await client.post(
        "/api/auth/login",
        json={"email": "creator@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"
    assert "密码" not in response.json()["detail"]


@pytest.mark.asyncio
async def test_article_runs_require_login_and_csrf(client):
    unauthenticated = await client.post("/api/articles/runs", json=create_run_payload())
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["code"] == "unauthenticated"

    auth_payload = await register(client)

    missing_csrf = await client.post("/api/articles/runs", json=create_run_payload())
    assert missing_csrf.status_code == 403
    assert missing_csrf.json()["code"] == "csrf_failed"

    created = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": auth_payload["csrf_token"]},
    )
    assert created.status_code == 201
    assert created.json()["status"] == "created"


@pytest.mark.asyncio
async def test_users_cannot_access_each_others_runs(client):
    user_a = await register(client, email="a@example.com")
    created = await client.post(
        "/api/articles/runs",
        json=create_run_payload(),
        headers={"X-CSRF-Token": user_a["csrf_token"]},
    )
    assert created.status_code == 201
    run_id = created.json()["run_id"]

    await client.post("/api/auth/logout", headers={"X-CSRF-Token": user_a["csrf_token"]})
    await register(client, email="b@example.com")

    response = await client.get(f"/api/articles/runs/{run_id}")
    assert response.status_code == 404
    assert response.json()["code"] == "run_not_found"


@pytest.mark.asyncio
async def test_admin_can_list_and_disable_users_while_regular_user_is_forbidden(client):
    user_payload = await register(client, email="regular@example.com")
    regular_csrf = user_payload["csrf_token"]

    forbidden = await client.get("/api/admin/users")
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "forbidden"

    await client.post("/api/auth/logout", headers={"X-CSRF-Token": regular_csrf})
    admin_payload = await register(client, email="admin@example.com", display_name="管理员")
    admin_csrf = admin_payload["csrf_token"]

    users = await client.get("/api/admin/users")
    assert users.status_code == 200
    user_rows = users.json()["items"]
    regular_user = next(item for item in user_rows if item["email"] == "regular@example.com")

    disabled = await client.post(
        f"/api/admin/users/{regular_user['id']}/disable",
        json={"reason": "测试禁用账号"},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"

    await client.post("/api/auth/logout", headers={"X-CSRF-Token": admin_csrf})
    login_disabled = await client.post(
        "/api/auth/login",
        json={"email": "regular@example.com", "password": "correct-horse-battery-staple"},
    )
    assert login_disabled.status_code == 403
    assert login_disabled.json()["code"] == "account_disabled"


@pytest.mark.asyncio
async def test_admin_quota_adjustment_updates_current_user_balance(client):
    user_payload = await register(client, email="writer@example.com")
    await client.post("/api/auth/logout", headers={"X-CSRF-Token": user_payload["csrf_token"]})
    admin_payload = await register(client, email="admin@example.com", display_name="管理员")

    users = await client.get("/api/admin/users")
    writer = next(item for item in users.json()["items"] if item["email"] == "writer@example.com")
    response = await client.post(
        f"/api/admin/users/{writer['id']}/quota-adjustments",
        json={"quota_type": "article_generation", "amount": 3, "reason": "人工补偿"},
        headers={"X-CSRF-Token": admin_payload["csrf_token"]},
    )

    assert response.status_code == 200
    balance = response.json()["balance"]
    assert balance["quota_type"] == "article_generation"
    assert balance["remaining_value"] >= 3
