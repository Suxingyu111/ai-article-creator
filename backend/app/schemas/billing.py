from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BillingCycle = Literal["monthly", "yearly", "lifetime"]
MembershipTier = Literal["free", "vip", "admin"]
PaymentRecordStatus = Literal[
    "created",
    "open",
    "paid",
    "active",
    "past_due",
    "failed",
    "canceled",
    "expired",
    "refunded",
    "disputed",
]
PaymentFulfillmentStatus = Literal["pending", "fulfilled", "failed", "reverted", "ignored"]


class BillingPlanRead(BaseModel):
    plan: Literal["vip"]
    billing_cycle: BillingCycle
    name: str
    amount: int
    currency: str
    mode: Literal["subscription", "payment"]
    features: list[str]


class BillingPlanListResponse(BaseModel):
    plans: list[BillingPlanRead]


class MembershipQuotaSnapshot(BaseModel):
    mode: Literal["limited", "unlimited"]
    period: str | None = None
    limit_value: int | None = None
    used_value: int = 0
    remaining_value: int | None = None


class MembershipSnapshot(BaseModel):
    tier: MembershipTier
    plan: Literal["free", "vip"]
    billing_cycle: BillingCycle | None = None
    status: str
    unlimited_usage: bool
    current_period_end: datetime | None = None
    source: str
    entitlements: list[str] = Field(default_factory=list)
    allowed_providers: list[str] = Field(default_factory=list)
    quotas: dict[str, MembershipQuotaSnapshot] = Field(default_factory=dict)


class CheckoutSessionRequest(BaseModel):
    plan: Literal["vip"] = "vip"
    billing_cycle: BillingCycle

    model_config = ConfigDict(extra="forbid")


class CheckoutSessionResponse(BaseModel):
    checkout_url: str
    session_id: str
    payment_record_id: str | None = None
    order_no: str | None = None


class CheckoutSessionStatusResponse(BaseModel):
    session_id: str
    payment_record_id: str
    order_no: str
    status: PaymentRecordStatus
    fulfillment_status: PaymentFulfillmentStatus
    membership: MembershipSnapshot | None = None


class CustomerPortalSessionResponse(BaseModel):
    portal_url: str
    session_id: str


class PaymentRecordRead(BaseModel):
    id: str
    order_no: str
    plan: Literal["vip"]
    billing_cycle: BillingCycle
    mode: Literal["subscription", "payment"]
    status: PaymentRecordStatus
    fulfillment_status: PaymentFulfillmentStatus
    amount_total: int | None = None
    currency: str | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    paid_at: datetime | None = None
    hosted_invoice_url: str | None = None
    invoice_pdf: str | None = None
    stripe_checkout_session_id: str | None = None
    stripe_subscription_id: str | None = None
    stripe_invoice_id: str | None = None
    stripe_payment_intent_id: str | None = None
    failure_code: str | None = None
    failure_message: str | None = None
    created_at: datetime
    updated_at: datetime


class PaymentRecordListResponse(BaseModel):
    items: list[PaymentRecordRead]
    next_cursor: str | None = None


class MembershipGrantRequest(BaseModel):
    plan: Literal["vip"] = "vip"
    billing_cycle: BillingCycle | Literal["trial", "comp"]
    ends_at: datetime | None = None
    reason: str = Field(..., min_length=2, max_length=500)

    model_config = ConfigDict(extra="forbid")


class MembershipGrantRevokeRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=500)

    model_config = ConfigDict(extra="forbid")


class MembershipGrantRead(BaseModel):
    id: str
    user_id: str
    plan: Literal["vip"]
    billing_cycle: str
    source: str
    source_id: str | None = None
    starts_at: datetime
    ends_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_reason: str | None = None


class AdminMembershipGrantResponse(BaseModel):
    user_id: str
    grant: MembershipGrantRead
    membership: MembershipSnapshot


class StripeWebhookResponse(BaseModel):
    received: bool = True
    duplicate: bool = False
    event_id: str
    event_type: str
