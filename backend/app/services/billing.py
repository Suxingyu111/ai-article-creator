from datetime import UTC, datetime
from typing import Any

import stripe
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.billing import MembershipGrant, Subscription, UserEntitlement
from app.models.enums import PlanCode, SubscriptionStatus
from app.models.stripe import StripeEvent
from app.models.users import User
from app.schemas.billing import (
    CheckoutSessionRequest,
    CheckoutSessionResponse,
    CustomerPortalSessionResponse,
    StripeWebhookResponse,
)


class BillingService:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def create_checkout_session(
        self,
        *,
        current_user: CurrentUser,
        payload: CheckoutSessionRequest,
    ) -> CheckoutSessionResponse:
        user = await self._get_user(current_user.id)
        client = self._stripe_client()
        price_id = self._price_for_cycle(payload.billing_cycle)
        subscription = await self._latest_subscription(user.id)
        customer_id = subscription.stripe_customer_id if subscription else None
        if not customer_id:
            customer = client.v1.customers.create(
                email=user.email,
                name=user.display_name,
                metadata={"user_id": user.id},
            )
            customer_id = _value(customer, "id")
            if subscription is None:
                subscription = Subscription(
                    id=new_prefixed_id("sub"),
                    user_id=user.id,
                    plan=PlanCode.free.value,
                    status=SubscriptionStatus.active.value,
                    source="internal",
                )
                self.session.add(subscription)
            subscription.stripe_customer_id = customer_id
            await self.session.flush()

        mode = "payment" if payload.billing_cycle == "lifetime" else "subscription"
        checkout_session = client.v1.checkout.sessions.create(
            customer=customer_id,
            client_reference_id=user.id,
            mode=mode,
            line_items=[{"price": price_id, "quantity": 1}],
            success_url=self._success_url(),
            cancel_url=self._cancel_url(),
            metadata={
                "user_id": user.id,
                "plan": payload.plan,
                "billing_cycle": payload.billing_cycle,
            },
        )
        if subscription is not None:
            subscription.stripe_checkout_session_id = _value(checkout_session, "id")
        await self.session.commit()
        return CheckoutSessionResponse(
            checkout_url=_value(checkout_session, "url"),
            session_id=_value(checkout_session, "id"),
        )

    async def create_customer_portal_session(
        self,
        *,
        current_user: CurrentUser,
    ) -> CustomerPortalSessionResponse:
        subscription = await self._latest_subscription(current_user.id)
        if subscription is None or not subscription.stripe_customer_id:
            raise AppError(
                status_code=409,
                code="stripe_customer_missing",
                detail="当前用户还没有 Stripe customer。",
            )
        client = self._stripe_client()
        portal_session = client.v1.billing_portal.sessions.create(
            customer=subscription.stripe_customer_id,
            return_url=self.settings.stripe_customer_portal_return_url
            or self.settings.billing_return_url,
        )
        return CustomerPortalSessionResponse(
            portal_url=_value(portal_session, "url"),
            session_id=_value(portal_session, "id"),
        )

    async def handle_webhook(
        self,
        *,
        payload: bytes,
        signature: str | None,
    ) -> StripeWebhookResponse:
        if not self.settings.stripe_webhook_secret:
            raise AppError(
                status_code=503,
                code="stripe_not_configured",
                detail="Stripe webhook secret 未配置。",
            )
        if not signature:
            raise AppError(status_code=400, code="stripe_signature_missing", detail="缺少签名。")
        client = self._stripe_client(require_secret_key=False)
        try:
            event = client.construct_event(
                payload,
                signature,
                self.settings.stripe_webhook_secret,
            )
        except Exception as exc:  # Stripe raises multiple parse/signature exceptions.
            raise AppError(
                status_code=400,
                code="stripe_signature_invalid",
                detail="签名无效。",
            ) from exc

        event_id = _value(event, "id")
        event_type = _value(event, "type")
        existing = await self.session.get(StripeEvent, event_id)
        if existing is not None and existing.processed:
            return StripeWebhookResponse(
                duplicate=True,
                event_id=event_id,
                event_type=event_type,
            )
        if existing is None:
            existing = StripeEvent(
                id=event_id,
                event_type=event_type,
                payload_json=_to_plain_dict(event),
                processed=False,
            )
            self.session.add(existing)
            await self.session.flush()

        try:
            await self._dispatch_webhook_event(event_type=event_type, event=event)
        except Exception as exc:
            existing.error_message = str(exc)
            await self.session.commit()
            raise
        existing.processed = True
        existing.error_message = None
        await self.session.commit()
        return StripeWebhookResponse(event_id=event_id, event_type=event_type)

    async def _dispatch_webhook_event(self, *, event_type: str, event: Any) -> None:
        obj = _value(_value(event, "data"), "object")
        if event_type == "checkout.session.completed":
            await self._handle_checkout_completed(obj)
        elif event_type in {"customer.subscription.created", "customer.subscription.updated"}:
            await self._handle_subscription_updated(obj)
        elif event_type == "customer.subscription.deleted":
            await self._handle_subscription_updated(obj, deleted=True)
        elif event_type == "invoice.paid":
            await self._handle_invoice_paid(obj)
        elif event_type == "invoice.payment_failed":
            await self._handle_invoice_payment_failed(obj)
        elif event_type in {"charge.refunded", "refund.created", "charge.dispute.created"}:
            await self._handle_payment_reversal(obj, event_type=event_type)
        elif event_type == "entitlements.active_entitlement_summary.updated":
            await self._handle_entitlements_updated(obj)

    async def _handle_checkout_completed(self, checkout_session: Any) -> None:
        metadata = _value(checkout_session, "metadata") or {}
        user_id = metadata.get("user_id") or _value(checkout_session, "client_reference_id")
        if not user_id:
            raise AppError(status_code=400, code="stripe_user_missing", detail="缺少用户映射。")
        customer_id = _value(checkout_session, "customer")
        mode = _value(checkout_session, "mode")
        billing_cycle = metadata.get("billing_cycle")
        subscription = await self._latest_subscription(user_id)
        if mode == "payment" and billing_cycle == "lifetime":
            grant = MembershipGrant(
                id=new_prefixed_id("grant"),
                user_id=user_id,
                plan=PlanCode.vip.value,
                billing_cycle="lifetime",
                source="stripe_payment",
                source_id=_value(checkout_session, "payment_intent")
                or _value(checkout_session, "id"),
                metadata_json={"checkout_session_id": _value(checkout_session, "id")},
            )
            self.session.add(grant)
            await self._upsert_subscription(
                user_id=user_id,
                subscription=subscription,
                customer_id=customer_id,
                plan=PlanCode.vip.value,
                status=SubscriptionStatus.active.value,
                billing_cycle="lifetime",
                source="stripe_payment",
                checkout_session_id=_value(checkout_session, "id"),
                lifetime=True,
            )
            return
        await self._upsert_subscription(
            user_id=user_id,
            subscription=subscription,
            customer_id=customer_id,
            stripe_subscription_id=_value(checkout_session, "subscription"),
            plan=PlanCode.vip.value,
            status=SubscriptionStatus.active.value,
            billing_cycle=billing_cycle,
            source="stripe_subscription",
            checkout_session_id=_value(checkout_session, "id"),
        )

    async def _handle_subscription_updated(
        self,
        subscription_obj: Any,
        *,
        deleted: bool = False,
    ) -> None:
        stripe_subscription_id = _value(subscription_obj, "id")
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_subscription_id,
            )
        )
        subscription = result.scalar_one_or_none()
        if subscription is None:
            customer_id = _value(subscription_obj, "customer")
            user = await self._user_by_customer(customer_id)
            if user is None:
                return
            subscription = Subscription(
                id=new_prefixed_id("sub"),
                user_id=user.id,
                plan=PlanCode.vip.value,
                stripe_customer_id=customer_id,
                stripe_subscription_id=stripe_subscription_id,
                source="stripe_subscription",
            )
            self.session.add(subscription)
        stripe_status = _value(subscription_obj, "status") or "active"
        subscription.status = SubscriptionStatus.cancelled.value
        if not deleted:
            subscription.status = _map_subscription_status(stripe_status)
        subscription.plan = PlanCode.vip.value
        subscription.current_period_start = _datetime_from_timestamp(
            _value(subscription_obj, "current_period_start")
        )
        subscription.current_period_end = _datetime_from_timestamp(
            _value(subscription_obj, "current_period_end")
        )
        subscription.cancel_at_period_end = bool(
            _value(subscription_obj, "cancel_at_period_end") or False
        )
        subscription.ended_at = _datetime_from_timestamp(_value(subscription_obj, "ended_at"))

    async def _handle_invoice_paid(self, invoice: Any) -> None:
        await self._set_subscription_status(
            _value(invoice, "subscription"),
            SubscriptionStatus.active.value,
        )

    async def _handle_invoice_payment_failed(self, invoice: Any) -> None:
        await self._set_subscription_status(
            _value(invoice, "subscription"),
            SubscriptionStatus.past_due.value,
        )

    async def _handle_payment_reversal(self, obj: Any, *, event_type: str) -> None:
        source_id = _value(obj, "payment_intent") or _value(obj, "id")
        result = await self.session.execute(
            select(MembershipGrant).where(MembershipGrant.source_id == source_id)
        )
        grant = result.scalar_one_or_none()
        if grant is not None:
            grant.revoked_at = datetime.now(UTC)
            grant.revoked_reason = event_type

    async def _handle_entitlements_updated(self, obj: Any) -> None:
        customer_id = _value(obj, "customer")
        user = await self._user_by_customer(customer_id)
        if user is None:
            return
        entitlements = _value(obj, "entitlements") or _value(obj, "data") or []
        if isinstance(entitlements, dict):
            entitlements = entitlements.get("data", [])
        for entitlement in entitlements:
            lookup_key = _value(_value(entitlement, "feature") or entitlement, "lookup_key")
            if not lookup_key:
                continue
            existing = await self.session.execute(
                select(UserEntitlement).where(
                    UserEntitlement.user_id == user.id,
                    UserEntitlement.lookup_key == lookup_key,
                )
            )
            row = existing.scalar_one_or_none()
            if row is None:
                self.session.add(
                    UserEntitlement(
                        id=new_prefixed_id("ent"),
                        user_id=user.id,
                        lookup_key=lookup_key,
                        enabled=True,
                        source="stripe",
                    )
                )
            else:
                row.enabled = True
                row.source = "stripe"

    async def _set_subscription_status(
        self,
        stripe_subscription_id: str | None,
        status: str,
    ) -> None:
        if not stripe_subscription_id:
            return
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_subscription_id,
            )
        )
        subscription = result.scalar_one_or_none()
        if subscription is not None:
            subscription.status = status

    async def _upsert_subscription(
        self,
        *,
        user_id: str,
        subscription: Subscription | None,
        customer_id: str | None,
        plan: str,
        status: str,
        billing_cycle: str | None,
        source: str,
        stripe_subscription_id: str | None = None,
        checkout_session_id: str | None = None,
        lifetime: bool = False,
    ) -> Subscription:
        if subscription is None:
            subscription = Subscription(id=new_prefixed_id("sub"), user_id=user_id)
            self.session.add(subscription)
        subscription.plan = plan
        subscription.status = status
        subscription.billing_cycle = billing_cycle
        subscription.source = source
        subscription.stripe_customer_id = customer_id
        subscription.stripe_subscription_id = stripe_subscription_id
        subscription.stripe_checkout_session_id = checkout_session_id
        if lifetime:
            subscription.lifetime_granted_at = datetime.now(UTC)
        return subscription

    async def _get_user(self, user_id: str) -> User:
        user = await self.session.get(User, user_id)
        if user is None:
            raise AppError(status_code=404, code="user_not_found", detail="用户不存在。")
        return user

    async def _latest_subscription(self, user_id: str) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription)
            .where(Subscription.user_id == user_id)
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _user_by_customer(self, customer_id: str | None) -> User | None:
        if not customer_id:
            return None
        result = await self.session.execute(
            select(User)
            .join(Subscription, Subscription.user_id == User.id)
            .where(Subscription.stripe_customer_id == customer_id)
            .limit(1)
        )
        return result.scalar_one_or_none()

    def _price_for_cycle(self, billing_cycle: str) -> str:
        mapping = {
            "monthly": self.settings.stripe_price_vip_monthly,
            "yearly": self.settings.stripe_price_vip_yearly,
            "lifetime": self.settings.stripe_price_vip_lifetime,
        }
        price_id = mapping.get(billing_cycle)
        if not price_id:
            raise AppError(
                status_code=503,
                code="stripe_not_configured",
                detail="Stripe 价格未配置。",
            )
        return price_id

    def _stripe_client(self, *, require_secret_key: bool = True):
        if require_secret_key and not self.settings.stripe_secret_key:
            raise AppError(
                status_code=503,
                code="stripe_not_configured",
                detail="Stripe secret key 未配置。",
            )
        return stripe.StripeClient(self.settings.stripe_secret_key or "sk_test_placeholder")

    def _success_url(self) -> str:
        return self.settings.stripe_success_url or (
            f"{self.settings.billing_return_url}?checkout=success&session_id={{CHECKOUT_SESSION_ID}}"
        )

    def _cancel_url(self) -> str:
        return self.settings.stripe_cancel_url or (
            f"{self.settings.billing_return_url}?checkout=cancel"
        )


def _value(obj: Any, key: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _to_plain_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict_recursive"):
        return obj.to_dict_recursive()
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return {"id": _value(obj, "id"), "type": _value(obj, "type")}


def _datetime_from_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _map_subscription_status(status: str) -> str:
    mapping = {
        "active": SubscriptionStatus.active.value,
        "trialing": SubscriptionStatus.trialing.value,
        "past_due": SubscriptionStatus.past_due.value,
        "unpaid": SubscriptionStatus.past_due.value,
        "canceled": SubscriptionStatus.cancelled.value,
        "cancelled": SubscriptionStatus.cancelled.value,
    }
    return mapping.get(status, SubscriptionStatus.expired.value)
