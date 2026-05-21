import pytest

from app.core.config import get_settings

PASSWORD = "correct-horse-battery-staple"


async def register(client, *, email: str, display_name: str = "创作者") -> dict:
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": display_name},
    )
    assert response.status_code == 201
    return response.json()


async def logout(client, csrf_token: str) -> None:
    response = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_token})
    assert response.status_code == 200


def configure_stripe(monkeypatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_mock")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_mock")
    monkeypatch.setenv("STRIPE_PRICE_VIP_MONTHLY", "price_monthly")
    monkeypatch.setenv("STRIPE_PRICE_VIP_YEARLY", "price_yearly")
    monkeypatch.setenv("STRIPE_PRICE_VIP_LIFETIME", "price_lifetime")
    get_settings.cache_clear()


class FakeStripeClient:
    captured: dict[str, dict] = {}
    event: dict | None = None

    def __init__(self, *_args, **_kwargs):
        pass

    def construct_event(self, _payload, sig_header, secret):
        assert sig_header == "test_signature"
        assert secret == "whsec_mock"
        assert self.event is not None
        return self.event

    class v1:
        class checkout:
            class sessions:
                @staticmethod
                def create(params=None, options=None):
                    assert options is not None
                    FakeStripeClient.captured["checkout"] = params
                    FakeStripeClient.captured["checkout_options"] = options
                    return {
                        "id": "cs_test_123",
                        "url": "https://checkout.example/session",
                        "expires_at": 1790000000,
                        "amount_subtotal": 19000,
                        "amount_total": 19000,
                        "currency": "usd",
                    }

        class billing_portal:
            class sessions:
                @staticmethod
                def create(params=None, options=None):
                    assert options is None
                    FakeStripeClient.captured["portal"] = params
                    return {"id": "bps_test_123", "url": "https://portal.example/session"}

        class customers:
            @staticmethod
            def create(params=None, options=None):
                assert options is None
                FakeStripeClient.captured["customer"] = params
                return {"id": "cus_test_123"}


@pytest.fixture(autouse=True)
def reset_fake_stripe():
    FakeStripeClient.captured = {}
    FakeStripeClient.event = None


@pytest.mark.asyncio
async def test_checkout_creates_payment_record_and_status_for_current_user(client, monkeypatch):
    configure_stripe(monkeypatch)
    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    auth = await register(client, email="payer@example.com")

    checkout = await client.post(
        "/api/billing/checkout-sessions",
        json={"plan": "vip", "billing_cycle": "yearly"},
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )

    assert checkout.status_code == 200
    checkout_payload = checkout.json()
    assert checkout_payload["checkout_url"] == "https://checkout.example/session"
    assert checkout_payload["session_id"] == "cs_test_123"
    assert checkout_payload["payment_record_id"].startswith("pay_")
    assert checkout_payload["order_no"].startswith("AIAC")

    checkout_kwargs = FakeStripeClient.captured["checkout"]
    assert checkout_kwargs["mode"] == "subscription"
    assert checkout_kwargs["metadata"]["payment_record_id"] == checkout_payload["payment_record_id"]
    assert checkout_kwargs["metadata"]["order_no"] == checkout_payload["order_no"]
    assert FakeStripeClient.captured["checkout_options"]["idempotency_key"] == (
        f"checkout:{checkout_payload['payment_record_id']}"
    )

    records = await client.get("/api/billing/payment-records")
    assert records.status_code == 200
    assert records.json()["items"][0]["id"] == checkout_payload["payment_record_id"]
    assert records.json()["items"][0]["status"] == "open"

    status = await client.get(
        f"/api/billing/checkout-sessions/{checkout_payload['session_id']}/status"
    )
    assert status.status_code == 200
    assert status.json()["payment_record_id"] == checkout_payload["payment_record_id"]
    assert status.json()["fulfillment_status"] == "pending"


@pytest.mark.asyncio
async def test_payment_records_are_scoped_to_current_user(client, monkeypatch):
    configure_stripe(monkeypatch)
    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    first = await register(client, email="first@example.com")
    created = await client.post(
        "/api/billing/checkout-sessions",
        json={"plan": "vip", "billing_cycle": "monthly"},
        headers={"X-CSRF-Token": first["csrf_token"]},
    )
    assert created.status_code == 200
    payment_record_id = created.json()["payment_record_id"]
    await logout(client, first["csrf_token"])

    second = await register(client, email="second@example.com")
    list_response = await client.get("/api/billing/payment-records")
    assert list_response.status_code == 200
    assert list_response.json()["items"] == []

    detail = await client.get(f"/api/billing/payment-records/{payment_record_id}")
    assert detail.status_code == 404

    status = await client.get("/api/billing/checkout-sessions/cs_test_123/status")
    assert status.status_code == 404

    await logout(client, second["csrf_token"])


@pytest.mark.asyncio
async def test_checkout_completed_fulfills_lifetime_payment_once(client, monkeypatch):
    configure_stripe(monkeypatch)
    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    auth = await register(client, email="lifetime@example.com")
    checkout = await client.post(
        "/api/billing/checkout-sessions",
        json={"plan": "vip", "billing_cycle": "lifetime"},
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert checkout.status_code == 200
    checkout_payload = checkout.json()

    FakeStripeClient.event = {
        "id": "evt_lifetime_completed",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": checkout_payload["session_id"],
                "mode": "payment",
                "customer": "cus_test_123",
                "payment_intent": "pi_lifetime",
                "amount_subtotal": 39900,
                "amount_total": 39900,
                "currency": "usd",
                "payment_status": "paid",
                "metadata": {
                    "user_id": auth["user"]["id"],
                    "payment_record_id": checkout_payload["payment_record_id"],
                    "order_no": checkout_payload["order_no"],
                    "plan": "vip",
                    "billing_cycle": "lifetime",
                },
            }
        },
    }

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

    status = await client.get(
        f"/api/billing/checkout-sessions/{checkout_payload['session_id']}/status"
    )
    assert status.json()["status"] == "active"
    assert status.json()["fulfillment_status"] == "fulfilled"
    assert status.json()["membership"]["tier"] == "vip"
    assert status.json()["membership"]["billing_cycle"] == "lifetime"

    records = await client.get("/api/billing/payment-records")
    assert records.json()["items"][0]["stripe_payment_intent_id"] == "pi_lifetime"


@pytest.mark.asyncio
async def test_invoice_events_create_paid_and_failed_payment_records(client, monkeypatch):
    configure_stripe(monkeypatch)
    monkeypatch.setattr("app.services.billing.stripe.StripeClient", FakeStripeClient)

    auth = await register(client, email="invoice@example.com")
    checkout = await client.post(
        "/api/billing/checkout-sessions",
        json={"plan": "vip", "billing_cycle": "monthly"},
        headers={"X-CSRF-Token": auth["csrf_token"]},
    )
    assert checkout.status_code == 200

    FakeStripeClient.event = {
        "id": "evt_subscription_completed",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": checkout.json()["session_id"],
                "mode": "subscription",
                "customer": "cus_test_123",
                "subscription": "sub_stripe_123",
                "amount_total": 1900,
                "currency": "usd",
                "metadata": {
                    "user_id": auth["user"]["id"],
                    "payment_record_id": checkout.json()["payment_record_id"],
                    "order_no": checkout.json()["order_no"],
                    "plan": "vip",
                    "billing_cycle": "monthly",
                },
            }
        },
    }
    completed = await client.post(
        "/api/billing/stripe/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "test_signature"},
    )
    assert completed.status_code == 200

    FakeStripeClient.event = {
        "id": "evt_invoice_paid",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_paid_123",
                "customer": "cus_test_123",
                "subscription": "sub_stripe_123",
                "payment_intent": "pi_invoice_paid",
                "charge": "ch_paid",
                "amount_paid": 1900,
                "amount_due": 1900,
                "currency": "usd",
                "hosted_invoice_url": "https://invoice.example/paid",
                "invoice_pdf": "https://invoice.example/paid.pdf",
                "period_start": 1790000000,
                "period_end": 1792678400,
            }
        },
    }
    paid = await client.post(
        "/api/billing/stripe/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "test_signature"},
    )
    assert paid.status_code == 200

    FakeStripeClient.event = {
        "id": "evt_invoice_failed",
        "type": "invoice.payment_failed",
        "data": {
            "object": {
                "id": "in_failed_123",
                "customer": "cus_test_123",
                "subscription": "sub_stripe_123",
                "payment_intent": "pi_invoice_failed",
                "amount_due": 1900,
                "currency": "usd",
                "hosted_invoice_url": "https://invoice.example/failed",
            }
        },
    }
    failed = await client.post(
        "/api/billing/stripe/webhook",
        content=b"{}",
        headers={"Stripe-Signature": "test_signature"},
    )
    assert failed.status_code == 200

    records = await client.get("/api/billing/payment-records")
    statuses = {item["stripe_invoice_id"]: item["status"] for item in records.json()["items"]}
    assert statuses["in_paid_123"] == "active"
    assert statuses["in_failed_123"] == "failed"

    membership = await client.get("/api/billing/membership")
    assert membership.json()["status"] == "past_due"
