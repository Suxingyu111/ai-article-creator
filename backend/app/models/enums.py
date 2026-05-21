from enum import StrEnum


class UserRole(StrEnum):
    user = "user"
    admin = "admin"


class UserStatus(StrEnum):
    active = "active"
    disabled = "disabled"
    deleted = "deleted"


class ArticleStatus(StrEnum):
    draft = "draft"
    generating = "generating"
    completed = "completed"
    archived = "archived"


class ArticleVersionStatus(StrEnum):
    draft = "draft"
    completed = "completed"
    exporting = "exporting"


class RunStatus(StrEnum):
    created = "created"
    running = "running"
    waiting_title = "waiting_title"
    waiting_outline = "waiting_outline"
    waiting_asset_plan = "waiting_asset_plan"
    generating_body = "generating_body"
    generating_assets = "generating_assets"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class PlanCode(StrEnum):
    free = "free"
    vip = "vip"
    # Deprecated compatibility values. MembershipPolicyService maps both to vip.
    pro = "pro"
    premium = "premium"


class SubscriptionStatus(StrEnum):
    active = "active"
    past_due = "past_due"
    cancelled = "cancelled"
    trialing = "trialing"
    expired = "expired"
    refunded = "refunded"
    revoked = "revoked"


class PaymentRecordStatus(StrEnum):
    created = "created"
    open = "open"
    paid = "paid"
    active = "active"
    past_due = "past_due"
    failed = "failed"
    canceled = "canceled"
    expired = "expired"
    refunded = "refunded"
    disputed = "disputed"


class PaymentFulfillmentStatus(StrEnum):
    pending = "pending"
    fulfilled = "fulfilled"
    failed = "failed"
    reverted = "reverted"
    ignored = "ignored"
