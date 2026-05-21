import pytest

from app.core.config import get_settings

PASSWORD = "correct-horse-battery-staple"


async def register(
    client,
    *,
    email: str,
    display_name: str = "创作者",
) -> dict:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": display_name},
    )
    assert response.status_code == 201
    return response.json()


async def logout(client, csrf_token: str) -> None:
    response = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert response.status_code == 200


def run_payload(*, visual_preference: list[str] | None = None) -> dict:
    return {
        "topic": "AI 会员体系如何提升内容创作效率",
        "audience": "中文自媒体作者",
        "tone": "专业但易懂",
        "target_platform": "wechat_longform",
        "expected_length": 2000,
        "visual_preference": visual_preference or ["svg", "mermaid", "iconify"],
    }


@pytest.mark.asyncio
async def test_free_user_membership_snapshot_limits_expensive_image_sources(client):
    auth = await register(client, email="free@example.com")

    membership = await client.get("/api/billing/membership")
    assert membership.status_code == 200
    payload = membership.json()
    assert payload["tier"] == "free"
    assert payload["plan"] == "free"
    assert payload["unlimited_usage"] is False
    assert payload["quotas"]["article_generation"]["mode"] == "limited"
    assert "svg" in payload["allowed_providers"]
    assert "nano_banana" not in payload["allowed_providers"]

    forbidden = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["nano_banana"]),
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )

    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "feature_forbidden"
    assert forbidden.json()["required_entitlement"] == "ai_image_generation"


@pytest.mark.asyncio
async def test_free_quota_and_concurrent_guard_use_membership_settings(client, monkeypatch):
    monkeypatch.setenv("FREE_ARTICLE_GENERATION_LIMIT", "2")
    monkeypatch.setenv("VIP_MAX_CONCURRENT_RUNS", "1")
    get_settings.cache_clear()
    auth = await register(client, email="free-guard@example.com")

    session = await client.get("/api/auth/session")
    assert session.json()["quotas"]["article_generation"]["remaining_value"] == 2

    first = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["svg"]),
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert first.status_code == 201

    second = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["svg"]),
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert second.status_code == 429
    assert second.json()["code"] == "membership_concurrent_run_limit"


@pytest.mark.asyncio
async def test_ai_assistant_is_vip_or_admin_entitlement_and_records_usage(client):
    free = await register(client, email="assistant-free@example.com")
    created = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["svg"]),
        headers={"X-CSRF-Token": free["csrf_token"]},
    )
    assert created.status_code == 201

    blocked = await client.post(
        f"/api/articles/{created.json()['article_id']}/assistant-actions",
        json={
            "version_id": None,
            "action": "optimize",
            "selection": {
                "text": "真正稀缺的已经不是信息，而是行动能力。",
                "block_ids": ["block_1"],
                "anchor_hash": "hash_1",
                "start_offset": 0,
                "end_offset": 18,
            },
            "instruction": None,
            "tone": None,
            "output_mode": "suggestion",
        },
        headers={"X-CSRF-Token": free["csrf_token"]},
    )
    assert blocked.status_code == 403
    assert blocked.json()["required_entitlement"] == "ai_edit_assistant"

    await logout(client, free["csrf_token"])
    admin = await register(client, email="admin@example.com", display_name="管理员")
    admin_run = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["nano_banana"]),
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    assert admin_run.status_code == 201
    allowed = await client.post(
        f"/api/articles/{admin_run.json()['article_id']}/assistant-actions",
        json={
            "version_id": None,
            "action": "optimize",
            "selection": {
                "text": "真正稀缺的已经不是信息，而是行动能力。",
                "block_ids": ["block_1"],
                "anchor_hash": "hash_1",
                "start_offset": 0,
                "end_offset": 18,
            },
            "instruction": None,
            "tone": None,
            "output_mode": "suggestion",
        },
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    assert allowed.status_code == 200

    usage = await client.get("/api/admin/membership-usage")
    assert usage.status_code == 200
    usage_items = usage.json()["summary"]
    assert any(item["usage_type"] == "ai_edit_assistant" for item in usage_items)


@pytest.mark.asyncio
async def test_vip_grant_allows_all_image_sources_and_skips_article_quota(client):
    user = await register(client, email="vip@example.com")
    await logout(client, user["csrf_token"])
    admin = await register(client, email="admin@example.com", display_name="管理员")

    users = await client.get("/api/admin/users")
    target = next(item for item in users.json()["items"] if item["email"] == "vip@example.com")

    grant = await client.post(
        f"/api/admin/users/{target['id']}/membership-grants",
        json={
            "plan": "vip",
            "billing_cycle": "lifetime",
            "ends_at": None,
            "reason": "测试授予永久会员",
        },
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    assert grant.status_code == 200
    assert grant.json()["membership"]["tier"] == "vip"
    assert grant.json()["grant"]["billing_cycle"] == "lifetime"

    await logout(client, admin["csrf_token"])
    vip = await client.post(
        "/api/auth/login",
        json={"email": "vip@example.com", "password": PASSWORD},
    )
    assert vip.status_code == 200
    before = vip.json()["quotas"]["article_generation"]["remaining_value"]

    created = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["nano_banana", "openai_image", "giphy"]),
        headers={"X-CSRF-Token": vip.json()["csrf_token"]},
    )
    assert created.status_code == 201

    membership = await client.get("/api/billing/membership")
    assert membership.json()["tier"] == "vip"
    assert membership.json()["quotas"]["article_generation"]["mode"] == "unlimited"
    assert "nano_banana" in membership.json()["allowed_providers"]

    session = await client.get("/api/auth/session")
    after = session.json()["quotas"]["article_generation"]["remaining_value"]
    assert after == before


@pytest.mark.asyncio
async def test_admin_can_use_all_providers_without_subscription_or_quota_consumption(client):
    admin = await register(client, email="admin@example.com", display_name="管理员")
    before = admin["quotas"]["article_generation"]["remaining_value"]

    created = await client.post(
        "/api/articles/runs",
        json=run_payload(visual_preference=["nano_banana", "openai_image", "giphy"]),
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    assert created.status_code == 201

    membership = await client.get("/api/billing/membership")
    payload = membership.json()
    assert payload["tier"] == "admin"
    assert payload["unlimited_usage"] is True
    assert payload["quotas"]["article_generation"]["mode"] == "unlimited"

    session = await client.get("/api/auth/session")
    after = session.json()["quotas"]["article_generation"]["remaining_value"]
    assert after == before


@pytest.mark.asyncio
async def test_admin_can_revoke_membership_grant_and_audit_action(client):
    user = await register(client, email="member@example.com")
    await logout(client, user["csrf_token"])
    admin = await register(client, email="admin@example.com", display_name="管理员")
    users = await client.get("/api/admin/users")
    target = next(item for item in users.json()["items"] if item["email"] == "member@example.com")

    grant_response = await client.post(
        f"/api/admin/users/{target['id']}/membership-grants",
        json={
            "plan": "vip",
            "billing_cycle": "lifetime",
            "ends_at": None,
            "reason": "测试授予会员",
        },
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    grant_id = grant_response.json()["grant"]["id"]

    revoked = await client.post(
        f"/api/admin/users/{target['id']}/membership-grants/{grant_id}/revoke",
        json={"reason": "测试撤销会员"},
        headers={"X-CSRF-Token": admin["csrf_token"]},
    )
    assert revoked.status_code == 200
    assert revoked.json()["membership"]["tier"] == "free"

    audit_logs = await client.get("/api/admin/audit-logs")
    actions = [item["action"] for item in audit_logs.json()["items"]]
    assert "membership.grant" in actions
    assert "membership.revoke" in actions


@pytest.mark.asyncio
async def test_checkout_and_portal_sessions_use_configured_billing_cycles(client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_mock")
    monkeypatch.setenv("STRIPE_PRICE_VIP_MONTHLY", "price_monthly")
    monkeypatch.setenv("STRIPE_PRICE_VIP_YEARLY", "price_yearly")
    monkeypatch.setenv("STRIPE_PRICE_VIP_LIFETIME", "price_lifetime")
    get_settings.cache_clear()

    captured: dict[str, dict] = {}

    class FakeStripeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        class v1:
            class checkout:
                class sessions:
                    @staticmethod
                    def create(params=None, options=None):
                        assert options is not None
                        captured["checkout"] = params
                        captured["checkout_options"] = options
                        return {"id": "cs_test_123", "url": "https://checkout.example/session"}

            class billing_portal:
                class sessions:
                    @staticmethod
                    def create(params=None, options=None):
                        assert options is None
                        captured["portal"] = params
                        return {"id": "bps_test_123", "url": "https://portal.example/session"}

            class customers:
                @staticmethod
                def create(params=None, options=None):
                    assert options is None
                    captured["customer"] = params
                    return {"id": "cus_test_123"}

    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    auth = await register(client, email="billing@example.com")
    checkout = await client.post(
        "/api/billing/checkout-sessions",
        json={"plan": "vip", "billing_cycle": "yearly"},
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )

    assert checkout.status_code == 200
    assert checkout.json()["checkout_url"] == "https://checkout.example/session"
    assert captured["checkout"]["mode"] == "subscription"
    assert captured["checkout"]["line_items"][0]["price"] == "price_yearly"
    assert captured["checkout"]["metadata"]["billing_cycle"] == "yearly"

    portal = await client.post(
        "/api/billing/customer-portal-sessions",
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert portal.status_code == 200
    assert portal.json()["portal_url"] == "https://portal.example/session"
    assert captured["portal"]["customer"] == "cus_test_123"


@pytest.mark.asyncio
async def test_stripe_webhook_is_idempotent_and_grants_lifetime_vip(client, monkeypatch):
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_mock")
    get_settings.cache_clear()

    event = {
        "id": "evt_lifetime_paid",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_lifetime",
                "mode": "payment",
                "customer": "cus_lifetime",
                "payment_intent": "pi_lifetime",
                "client_reference_id": None,
                "metadata": {
                    "user_id": "",
                    "plan": "vip",
                    "billing_cycle": "lifetime",
                },
            }
        },
    }

    class FakeStripeClient:
        def __init__(self, *_args, **_kwargs):
            pass

        def construct_event(self, payload, sig_header, secret):
            assert sig_header == "test_signature"
            assert secret == "whsec_mock"
            return event

    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    auth = await register(client, email="webhook@example.com")
    event["data"]["object"]["metadata"]["user_id"] = auth["user"]["id"]

    first = await client.post(
        "/api/billing/stripe/webhook",
        content=b'{"mock": true}',
        headers={"Stripe-Signature": "test_signature"},
    )
    second = await client.post(
        "/api/billing/stripe/webhook",
        content=b'{"mock": true}',
        headers={"Stripe-Signature": "test_signature"},
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["duplicate"] is True

    membership = await client.get("/api/billing/membership")
    assert membership.json()["tier"] == "vip"
    assert membership.json()["billing_cycle"] == "lifetime"
