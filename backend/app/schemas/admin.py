from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import QuotaSummary, SubscriptionSummary, UserSummary
from app.schemas.billing import MembershipGrantRead, MembershipSnapshot


class AdminUserListItem(UserSummary):
    subscription: SubscriptionSummary | None = None
    membership: MembershipSnapshot | None = None
    membership_grants: list[MembershipGrantRead] = Field(default_factory=list)
    quota_remaining: dict[str, int] = Field(default_factory=dict)


class AdminUserListResponse(BaseModel):
    items: list[AdminUserListItem]
    total: int


class AdminUserDetail(BaseModel):
    user: UserSummary
    subscription: SubscriptionSummary | None = None
    membership: MembershipSnapshot | None = None
    membership_grants: list[MembershipGrantRead] = Field(default_factory=list)
    quotas: dict[str, QuotaSummary] = Field(default_factory=dict)
    entitlements: list[str] = Field(default_factory=list)
    recent_security_events: list[dict] = Field(default_factory=list)


class AdminUserStatusResponse(BaseModel):
    id: str
    email: str
    status: str


class AdminReasonRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=500)

    model_config = ConfigDict(extra="forbid")


class AdminQuotaAdjustmentRequest(BaseModel):
    quota_type: str = Field(..., min_length=2, max_length=80)
    amount: int = Field(..., ge=-1000, le=1000)
    reason: str = Field(..., min_length=2, max_length=500)

    model_config = ConfigDict(extra="forbid")


class AdminQuotaAdjustmentResponse(BaseModel):
    user_id: str
    balance: QuotaSummary


class AdminAuditLogRead(BaseModel):
    id: str
    actor_user_id: str
    action: str
    target_type: str
    target_id: str
    reason: str
    created_at: datetime


class AdminAuditLogListResponse(BaseModel):
    items: list[AdminAuditLogRead]
    total: int


class AdminMembershipUsageSummaryItem(BaseModel):
    membership_tier: str
    usage_type: str
    provider: str | None = None
    amount: int
    estimated_cost_usd: float | None = None


class AdminMembershipUsageEventRead(BaseModel):
    id: str
    user_id: str
    membership_tier: str
    usage_type: str
    provider: str | None = None
    run_id: str | None = None
    amount: int
    estimated_cost_usd: float | None = None
    created_at: datetime


class AdminMembershipUsageResponse(BaseModel):
    summary: list[AdminMembershipUsageSummaryItem]
    recent_events: list[AdminMembershipUsageEventRead]


class AdminStripeWebhookFailureRead(BaseModel):
    id: str
    event_type: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class AdminStripeWebhookFailureListResponse(BaseModel):
    items: list[AdminStripeWebhookFailureRead]
    total: int
