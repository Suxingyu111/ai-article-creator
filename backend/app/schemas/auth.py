from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class UserSummary(BaseModel):
    id: str
    email: str
    display_name: str | None
    role: Literal["user", "admin"]
    status: Literal["active", "disabled", "deleted"]
    avatar_url: str | None = None
    locale: str = "zh-CN"
    timezone: str = "Asia/Shanghai"
    created_at: datetime
    last_login_at: datetime | None = None


class SubscriptionSummary(BaseModel):
    plan: Literal["free", "vip", "pro", "premium"]
    status: Literal["active", "past_due", "cancelled", "trialing", "expired", "refunded", "revoked"]
    billing_cycle: Literal["monthly", "yearly", "lifetime"] | None = None
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None


class QuotaSummary(BaseModel):
    quota_type: str
    period: str
    limit_value: int
    used_value: int
    remaining_value: int


class AuthSessionResponse(BaseModel):
    authenticated: bool
    user: UserSummary | None = None
    subscription: SubscriptionSummary | None = None
    entitlements: list[str] = Field(default_factory=list)
    quotas: dict[str, QuotaSummary] = Field(default_factory=dict)
    csrf_token: str | None = None


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=120)

    model_config = ConfigDict(extra="forbid")


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    model_config = ConfigDict(extra="forbid")


class UpdateMeRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=1000)
    locale: str | None = Field(default=None, max_length=20)
    timezone: str | None = Field(default=None, max_length=80)

    model_config = ConfigDict(extra="forbid")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)

    model_config = ConfigDict(extra="forbid")


class PasswordResetRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)

    model_config = ConfigDict(extra="forbid")


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=128)

    model_config = ConfigDict(extra="forbid")


class SessionInfo(BaseModel):
    id: str
    created_at: datetime
    last_seen_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime
    current: bool


class GenericMessage(BaseModel):
    message: str
