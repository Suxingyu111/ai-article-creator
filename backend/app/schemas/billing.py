from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BillingCycle = Literal["monthly", "yearly", "lifetime"]
MembershipTier = Literal["free", "vip", "admin"]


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


class CustomerPortalSessionResponse(BaseModel):
    portal_url: str
    session_id: str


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
