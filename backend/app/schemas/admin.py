from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.auth import QuotaSummary, SubscriptionSummary, UserSummary


class AdminUserListItem(UserSummary):
    subscription: SubscriptionSummary | None = None
    quota_remaining: dict[str, int] = Field(default_factory=dict)


class AdminUserListResponse(BaseModel):
    items: list[AdminUserListItem]
    total: int


class AdminUserDetail(BaseModel):
    user: UserSummary
    subscription: SubscriptionSummary | None = None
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
