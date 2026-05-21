from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import stripe
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.base import utc_now
from app.models.billing import (
    MembershipGrant,
    PaymentRecord,
    Subscription,
    UserEntitlement,
)
from app.models.enums import (
    PaymentFulfillmentStatus,
    PaymentRecordStatus,
    PlanCode,
    SubscriptionStatus,
)
from app.models.stripe import StripeEvent
from app.models.users import User
from app.schemas.billing import (
    BillingPlanListResponse,
    BillingPlanRead,
    CheckoutSessionRequest,
    CheckoutSessionResponse,
    CheckoutSessionStatusResponse,
    CustomerPortalSessionResponse,
    MembershipSnapshot,
    PaymentRecordListResponse,
    PaymentRecordRead,
    StripeWebhookResponse,
)
from app.services.membership import MembershipPolicyService


class BillingService:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def list_plans(self) -> BillingPlanListResponse:
        return BillingPlanListResponse(
            plans=[
                BillingPlanRead(
                    plan="vip",
                    billing_cycle="monthly",
                    name="VIP 月度",
                    amount=1900,
                    currency="usd",
                    mode="subscription",
                    features=["不限文章生成", "全部图片来源", "AI 生图和高级导出"],
                ),
                BillingPlanRead(
                    plan="vip",
                    billing_cycle="yearly",
                    name="VIP 年度",
                    amount=19000,
                    currency="usd",
                    mode="subscription",
                    features=["不限文章生成", "全部图片来源", "优先队列和更高并发"],
                ),
                BillingPlanRead(
                    plan="vip",
                    billing_cycle="lifetime",
                    name="VIP 永久",
                    amount=39900,
                    currency="usd",
                    mode="payment",
                    features=["永久 VIP 权益", "全部图片来源", "长期版本和素材能力"],
                ),
            ]
        )

    async def create_checkout_session(
        self,
        *,
        current_user: CurrentUser,
        payload: CheckoutSessionRequest,
    ) -> CheckoutSessionResponse:
        user = await self._get_user(current_user.id)
        client = self._stripe_client()
        price_id = self._price_for_cycle(payload.billing_cycle)
        mode = "payment" if payload.billing_cycle == "lifetime" else "subscription"
        subscription = await self._latest_subscription(user.id)
        customer_id = subscription.stripe_customer_id if subscription else None

        if not customer_id:
            customer = client.v1.customers.create(
                params={
                    "email": user.email,
                    "name": user.display_name,
                    "metadata": {"user_id": user.id},
                },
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

        payment_record = PaymentRecord(
            id=new_prefixed_id("pay"),
            order_no=self._new_order_no(),
            user_id=user.id,
            subscription_id=subscription.id if subscription else None,
            plan=PlanCode.vip.value,
            billing_cycle=payload.billing_cycle,
            mode=mode,
            status=PaymentRecordStatus.created.value,
            fulfillment_status=PaymentFulfillmentStatus.pending.value,
            stripe_customer_id=customer_id,
            stripe_price_id=price_id,
            amount_total=self._amount_for_cycle(payload.billing_cycle),
            currency="usd",
            metadata_json={"source": "checkout"},
        )
        self.session.add(payment_record)
        await self.session.flush()

        checkout_session = client.v1.checkout.sessions.create(
            params={
                "customer": customer_id,
                "client_reference_id": user.id,
                "mode": mode,
                "line_items": [{"price": price_id, "quantity": 1}],
                "success_url": self._success_url(),
                "cancel_url": self._cancel_url(),
                "metadata": {
                    "user_id": user.id,
                    "payment_record_id": payment_record.id,
                    "order_no": payment_record.order_no,
                    "plan": payload.plan,
                    "billing_cycle": payload.billing_cycle,
                },
            },
            options={"idempotency_key": f"checkout:{payment_record.id}"},
        )
        payment_record.stripe_checkout_session_id = _value(checkout_session, "id")
        payment_record.checkout_expires_at = _datetime_from_timestamp(
            _value(checkout_session, "expires_at")
        )
        payment_record.amount_subtotal = _value(checkout_session, "amount_subtotal")
        payment_record.amount_total = _value(checkout_session, "amount_total") or (
            payment_record.amount_total
        )
        payment_record.currency = _value(checkout_session, "currency") or payment_record.currency
        payment_record.status = PaymentRecordStatus.open.value
        if subscription is not None:
            subscription.stripe_checkout_session_id = payment_record.stripe_checkout_session_id
        await self.session.commit()
        return CheckoutSessionResponse(
            checkout_url=_value(checkout_session, "url"),
            session_id=payment_record.stripe_checkout_session_id or "",
            payment_record_id=payment_record.id,
            order_no=payment_record.order_no,
        )

    async def get_checkout_session_status(
        self,
        *,
        current_user: CurrentUser,
        session_id: str,
    ) -> CheckoutSessionStatusResponse:
        record = await self._payment_record_by_checkout_session(
            session_id,
            user_id=current_user.id,
        )
        if record is None:
            raise AppError(
                status_code=404,
                code="payment_record_not_found",
                detail="支付记录不存在。",
            )
        user = await self._get_user(current_user.id)
        membership = await self._membership_snapshot(user)
        return CheckoutSessionStatusResponse(
            session_id=record.stripe_checkout_session_id or session_id,
            payment_record_id=record.id,
            order_no=record.order_no,
            status=record.status,
            fulfillment_status=record.fulfillment_status,
            membership=membership,
        )

    async def list_payment_records(
        self,
        *,
        current_user: CurrentUser,
        limit: int = 20,
    ) -> PaymentRecordListResponse:
        safe_limit = min(max(limit, 1), 100)
        result = await self.session.execute(
            select(PaymentRecord)
            .where(PaymentRecord.user_id == current_user.id)
            .order_by(PaymentRecord.created_at.desc())
            .limit(safe_limit)
        )
        return PaymentRecordListResponse(
            items=[serialize_payment_record(row) for row in result.scalars().all()],
            next_cursor=None,
        )

    async def get_payment_record(
        self,
        *,
        current_user: CurrentUser,
        payment_record_id: str,
    ) -> PaymentRecordRead:
        record = await self.session.get(PaymentRecord, payment_record_id)
        if record is None or record.user_id != current_user.id:
            raise AppError(
                status_code=404,
                code="payment_record_not_found",
                detail="支付记录不存在。",
            )
        return serialize_payment_record(record)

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
            params={
                "customer": subscription.stripe_customer_id,
                "return_url": self.settings.stripe_customer_portal_return_url
                or self.settings.billing_return_url,
            },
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
        except Exception as exc:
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
        event_id = _value(event, "id")
        if event_type == "checkout.session.completed":
            await self._handle_checkout_completed(obj, event_id=event_id)
        elif event_type == "checkout.session.async_payment_succeeded":
            await self._handle_checkout_completed(obj, event_id=event_id)
        elif event_type == "checkout.session.async_payment_failed":
            await self._handle_checkout_failed(obj, event_id=event_id)
        elif event_type == "checkout.session.expired":
            await self._handle_checkout_expired(obj, event_id=event_id)
        elif event_type in {"customer.subscription.created", "customer.subscription.updated"}:
            await self._handle_subscription_updated(obj)
        elif event_type == "customer.subscription.deleted":
            await self._handle_subscription_updated(obj, deleted=True)
        elif event_type == "invoice.paid":
            await self._handle_invoice_paid(obj, event_id=event_id)
        elif event_type == "invoice.payment_failed":
            await self._handle_invoice_payment_failed(obj, event_id=event_id)
        elif event_type in {"charge.refunded", "refund.created", "charge.dispute.created"}:
            await self._handle_payment_reversal(obj, event_type=event_type, event_id=event_id)
        elif event_type == "entitlements.active_entitlement_summary.updated":
            await self._handle_entitlements_updated(obj)

    async def _handle_checkout_completed(self, checkout_session: Any, *, event_id: str) -> None:
        metadata = _value(checkout_session, "metadata") or {}
        user_id = metadata.get("user_id") or _value(checkout_session, "client_reference_id")
        if not user_id:
            raise AppError(status_code=400, code="stripe_user_missing", detail="缺少用户映射。")
        customer_id = _value(checkout_session, "customer")
        mode = _value(checkout_session, "mode")
        billing_cycle = metadata.get("billing_cycle")
        subscription = await self._latest_subscription(user_id)
        record = await self._payment_record_for_checkout(checkout_session, user_id=user_id)
        self._sync_record_from_checkout(record, checkout_session, event_id=event_id)
        record.status = PaymentRecordStatus.paid.value

        if mode == "payment" and billing_cycle == "lifetime":
            source_id = _value(checkout_session, "payment_intent") or _value(
                checkout_session,
                "id",
            )
            grant = await self._grant_by_source("stripe_payment", source_id)
            if grant is None:
                grant = MembershipGrant(
                    id=new_prefixed_id("grant"),
                    user_id=user_id,
                    plan=PlanCode.vip.value,
                    billing_cycle="lifetime",
                    source="stripe_payment",
                    source_id=source_id,
                    metadata_json={"checkout_session_id": _value(checkout_session, "id")},
                )
                self.session.add(grant)
                await self.session.flush()
            subscription = await self._upsert_subscription(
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
            record.subscription_id = subscription.id
            record.membership_grant_id = grant.id
            record.status = PaymentRecordStatus.active.value
            record.fulfillment_status = PaymentFulfillmentStatus.fulfilled.value
            record.paid_at = record.paid_at or utc_now()
            return

        subscription = await self._upsert_subscription(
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
        record.subscription_id = subscription.id
        record.stripe_subscription_id = subscription.stripe_subscription_id
        record.status = PaymentRecordStatus.active.value
        record.fulfillment_status = PaymentFulfillmentStatus.fulfilled.value
        record.paid_at = record.paid_at or utc_now()

    async def _handle_checkout_failed(self, checkout_session: Any, *, event_id: str) -> None:
        record = await self._payment_record_for_checkout(checkout_session, user_id=None)
        self._sync_record_from_checkout(record, checkout_session, event_id=event_id)
        record.status = PaymentRecordStatus.failed.value
        record.fulfillment_status = PaymentFulfillmentStatus.failed.value
        record.failed_at = utc_now()

    async def _handle_checkout_expired(self, checkout_session: Any, *, event_id: str) -> None:
        record = await self._payment_record_for_checkout(checkout_session, user_id=None)
        self._sync_record_from_checkout(record, checkout_session, event_id=event_id)
        record.status = PaymentRecordStatus.expired.value
        record.fulfillment_status = PaymentFulfillmentStatus.ignored.value
        record.canceled_at = utc_now()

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
        price = _extract_price(subscription_obj)
        if price is not None:
            subscription.stripe_price_id = _value(price, "id")
            subscription.stripe_product_id = _value(price, "product")

    async def _handle_invoice_paid(self, invoice: Any, *, event_id: str) -> None:
        subscription = await self._set_subscription_status(
            _value(invoice, "subscription"),
            SubscriptionStatus.active.value,
        )
        record = await self._payment_record_for_invoice(invoice, status=PaymentRecordStatus.active)
        record.fulfillment_status = PaymentFulfillmentStatus.fulfilled.value
        record.latest_stripe_event_id = event_id
        record.paid_at = record.paid_at or utc_now()
        if subscription is not None:
            record.subscription_id = subscription.id
            record.user_id = subscription.user_id
            subscription.current_period_start = (
                record.period_start or subscription.current_period_start
            )
            subscription.current_period_end = record.period_end or subscription.current_period_end

    async def _handle_invoice_payment_failed(self, invoice: Any, *, event_id: str) -> None:
        subscription = await self._set_subscription_status(
            _value(invoice, "subscription"),
            SubscriptionStatus.past_due.value,
        )
        record = await self._payment_record_for_invoice(invoice, status=PaymentRecordStatus.failed)
        record.fulfillment_status = PaymentFulfillmentStatus.failed.value
        record.latest_stripe_event_id = event_id
        record.failed_at = utc_now()
        record.failure_code = _value(_value(invoice, "last_payment_error"), "code")
        record.failure_message = _value(_value(invoice, "last_payment_error"), "message")
        if subscription is not None:
            record.subscription_id = subscription.id
            record.user_id = subscription.user_id

    async def _handle_payment_reversal(
        self,
        obj: Any,
        *,
        event_type: str,
        event_id: str,
    ) -> None:
        source_id = _value(obj, "payment_intent") or _value(obj, "id")
        status = (
            PaymentRecordStatus.disputed.value
            if event_type == "charge.dispute.created"
            else PaymentRecordStatus.refunded.value
        )
        record = await self._payment_record_by_payment_intent(source_id)
        if record is not None:
            record.status = status
            record.fulfillment_status = PaymentFulfillmentStatus.reverted.value
            record.refunded_at = utc_now()
            record.latest_stripe_event_id = event_id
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
    ) -> Subscription | None:
        if not stripe_subscription_id:
            return None
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_subscription_id,
            )
        )
        subscription = result.scalar_one_or_none()
        if subscription is not None:
            subscription.status = status
        return subscription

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
            await self.session.flush()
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

    async def _payment_record_for_checkout(
        self,
        checkout_session: Any,
        *,
        user_id: str | None,
    ) -> PaymentRecord:
        metadata = _value(checkout_session, "metadata") or {}
        record = None
        payment_record_id = metadata.get("payment_record_id")
        if payment_record_id:
            record = await self.session.get(PaymentRecord, payment_record_id)
        if record is None:
            record = await self._payment_record_by_checkout_session(_value(checkout_session, "id"))
        if record is not None:
            return record

        resolved_user_id = user_id or metadata.get("user_id") or _value(
            checkout_session,
            "client_reference_id",
        )
        if not resolved_user_id:
            raise AppError(status_code=400, code="stripe_user_missing", detail="缺少用户映射。")
        record = PaymentRecord(
            id=new_prefixed_id("pay"),
            order_no=metadata.get("order_no") or self._new_order_no(),
            user_id=resolved_user_id,
            plan=metadata.get("plan") or PlanCode.vip.value,
            billing_cycle=metadata.get("billing_cycle") or "monthly",
            mode=_value(checkout_session, "mode") or "subscription",
            status=PaymentRecordStatus.created.value,
            fulfillment_status=PaymentFulfillmentStatus.pending.value,
            metadata_json={"source": "webhook_recovery"},
        )
        self.session.add(record)
        await self.session.flush()
        return record

    async def _payment_record_for_invoice(
        self,
        invoice: Any,
        *,
        status: PaymentRecordStatus,
    ) -> PaymentRecord:
        invoice_id = _value(invoice, "id")
        result = await self.session.execute(
            select(PaymentRecord).where(PaymentRecord.stripe_invoice_id == invoice_id)
        )
        record = result.scalar_one_or_none()
        if record is None:
            user = await self._user_by_customer(_value(invoice, "customer"))
            subscription = await self._subscription_by_stripe(_value(invoice, "subscription"))
            user_id = (
                subscription.user_id
                if subscription is not None
                else user.id
                if user is not None
                else None
            )
            if not user_id:
                raise AppError(status_code=400, code="stripe_user_missing", detail="缺少用户映射。")
            record = PaymentRecord(
                id=new_prefixed_id("pay"),
                order_no=self._new_order_no(),
                user_id=user_id,
                subscription_id=subscription.id if subscription else None,
                plan=PlanCode.vip.value,
                billing_cycle=subscription.billing_cycle if subscription else "monthly",
                mode="subscription",
                status=status.value,
                fulfillment_status=PaymentFulfillmentStatus.pending.value,
                metadata_json={"source": "invoice"},
            )
            self.session.add(record)
            await self.session.flush()
        record.status = status.value
        record.stripe_invoice_id = invoice_id
        record.stripe_customer_id = _value(invoice, "customer")
        record.stripe_subscription_id = _value(invoice, "subscription")
        record.stripe_payment_intent_id = _value(invoice, "payment_intent")
        record.stripe_charge_id = _value(invoice, "charge")
        record.amount_total = _value(invoice, "amount_paid") or _value(invoice, "amount_due")
        record.currency = _value(invoice, "currency")
        record.hosted_invoice_url = _value(invoice, "hosted_invoice_url")
        record.invoice_pdf = _value(invoice, "invoice_pdf")
        record.period_start = _datetime_from_timestamp(_value(invoice, "period_start"))
        record.period_end = _datetime_from_timestamp(_value(invoice, "period_end"))
        return record

    def _sync_record_from_checkout(
        self,
        record: PaymentRecord,
        checkout_session: Any,
        *,
        event_id: str,
    ) -> None:
        record.stripe_checkout_session_id = _value(checkout_session, "id")
        record.stripe_customer_id = _value(checkout_session, "customer")
        record.stripe_subscription_id = _value(checkout_session, "subscription")
        record.stripe_payment_intent_id = _value(checkout_session, "payment_intent")
        record.amount_subtotal = _value(checkout_session, "amount_subtotal")
        record.amount_total = _value(checkout_session, "amount_total") or record.amount_total
        record.currency = _value(checkout_session, "currency") or record.currency
        record.latest_stripe_event_id = event_id
        metadata = _value(checkout_session, "metadata") or {}
        record.metadata_json = {
            **(record.metadata_json or {}),
            "checkout_payment_status": _value(checkout_session, "payment_status"),
            "metadata": dict(metadata),
        }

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

    async def _subscription_by_stripe(
        self,
        stripe_subscription_id: str | None,
    ) -> Subscription | None:
        if not stripe_subscription_id:
            return None
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == stripe_subscription_id,
            )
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

    async def _payment_record_by_checkout_session(
        self,
        checkout_session_id: str | None,
        *,
        user_id: str | None = None,
    ) -> PaymentRecord | None:
        if not checkout_session_id:
            return None
        statement = select(PaymentRecord).where(
            PaymentRecord.stripe_checkout_session_id == checkout_session_id
        )
        if user_id is not None:
            statement = statement.where(PaymentRecord.user_id == user_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def _payment_record_by_payment_intent(
        self,
        payment_intent_id: str | None,
    ) -> PaymentRecord | None:
        if not payment_intent_id:
            return None
        result = await self.session.execute(
            select(PaymentRecord).where(
                PaymentRecord.stripe_payment_intent_id == payment_intent_id
            )
        )
        return result.scalar_one_or_none()

    async def _grant_by_source(self, source: str, source_id: str | None) -> MembershipGrant | None:
        if not source_id:
            return None
        result = await self.session.execute(
            select(MembershipGrant).where(
                MembershipGrant.source == source,
                MembershipGrant.source_id == source_id,
            )
        )
        return result.scalar_one_or_none()

    async def _membership_snapshot(self, user: User) -> MembershipSnapshot:
        return await MembershipPolicyService(session=self.session, settings=self.settings).snapshot(
            user=user
        )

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

    def _amount_for_cycle(self, billing_cycle: str) -> int:
        return {"monthly": 1900, "yearly": 19000, "lifetime": 39900}.get(billing_cycle, 0)

    def _new_order_no(self) -> str:
        prefix = self.settings.billing_order_no_prefix.strip() or "AIAC"
        return f"{prefix}{utc_now():%Y%m%d}{uuid4().hex[:8].upper()}"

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


def serialize_payment_record(record: PaymentRecord) -> PaymentRecordRead:
    return PaymentRecordRead(
        id=record.id,
        order_no=record.order_no,
        plan="vip",
        billing_cycle=record.billing_cycle,
        mode=record.mode,
        status=record.status,
        fulfillment_status=record.fulfillment_status,
        amount_total=record.amount_total,
        currency=record.currency,
        period_start=record.period_start,
        period_end=record.period_end,
        paid_at=record.paid_at,
        hosted_invoice_url=record.hosted_invoice_url,
        invoice_pdf=record.invoice_pdf,
        stripe_checkout_session_id=record.stripe_checkout_session_id,
        stripe_subscription_id=record.stripe_subscription_id,
        stripe_invoice_id=record.stripe_invoice_id,
        stripe_payment_intent_id=record.stripe_payment_intent_id,
        failure_code=record.failure_code,
        failure_message=record.failure_message,
        created_at=record.created_at,
        updated_at=record.updated_at,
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


def _extract_price(subscription_obj: Any) -> Any:
    items = _value(subscription_obj, "items")
    data = _value(items, "data")
    if not data:
        return None
    item = data[0]
    return _value(item, "price") or _value(_value(item, "plan"), "price")
