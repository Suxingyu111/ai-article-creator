from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.auth import AdminAuditLog
from app.models.base import utc_now
from app.models.billing import (
    MembershipGrant,
    MembershipUsageEvent,
    QuotaBalance,
    Subscription,
)
from app.models.enums import PlanCode, SubscriptionStatus, UserRole
from app.models.users import User
from app.schemas.billing import MembershipGrantRead, MembershipQuotaSnapshot, MembershipSnapshot
from app.services.auth import (
    PLAN_ENTITLEMENTS,
    VISUAL_STRATEGY_ENTITLEMENTS,
    QuotaService,
    current_period,
)

ALL_IMAGE_PROVIDERS = [
    "pexels",
    "unsplash",
    "pixabay",
    "openverse",
    "nano_banana",
    "openai_image",
    "mermaid",
    "iconify",
    "local_meme_template",
    "imgflip",
    "giphy",
    "bing_meme",
    "svg",
]

UNLIMITED_QUOTA_TYPES = [
    "article_generation",
    "stock_search",
    "ai_image_generation",
    "advanced_export",
    "ai_edit_assistant",
]

VIP_COMPAT_PLANS = {PlanCode.vip.value, PlanCode.pro.value, PlanCode.premium.value}
ACTIVE_SUBSCRIPTION_STATUSES = {
    SubscriptionStatus.active.value,
    SubscriptionStatus.trialing.value,
}


@dataclass(frozen=True)
class MembershipContext:
    user_id: str
    role: str
    tier: str
    plan: str
    billing_cycle: str | None
    status: str
    unlimited_usage: bool
    allowed_entitlements: set[str]
    allowed_providers: list[str]
    current_period_end: datetime | None
    source: str


def parse_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def serialize_grant(grant: MembershipGrant) -> MembershipGrantRead:
    return MembershipGrantRead(
        id=grant.id,
        user_id=grant.user_id,
        plan="vip",
        billing_cycle=grant.billing_cycle,
        source=grant.source,
        source_id=grant.source_id,
        starts_at=grant.starts_at,
        ends_at=grant.ends_at,
        revoked_at=grant.revoked_at,
        revoked_reason=grant.revoked_reason,
    )


class MembershipPolicyService:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def get_context_for_user_id(self, user_id: str) -> MembershipContext:
        user = await self.session.get(User, user_id)
        if user is None:
            raise AppError(status_code=404, code="user_not_found", detail="用户不存在。")
        return await self.get_context(user=user)

    async def get_context(self, *, user: User) -> MembershipContext:
        if (
            self.settings.admin_membership_bypass_enabled
            and user.role == UserRole.admin.value
        ):
            return MembershipContext(
                user_id=user.id,
                role=user.role,
                tier="admin",
                plan="vip",
                billing_cycle=None,
                status="active",
                unlimited_usage=True,
                allowed_entitlements=set(PLAN_ENTITLEMENTS[PlanCode.vip.value]),
                allowed_providers=self._vip_allowed_providers(),
                current_period_end=None,
                source="admin_role",
            )

        active_grant = await self._active_grant(user.id)
        if active_grant is not None:
            return MembershipContext(
                user_id=user.id,
                role=user.role,
                tier="vip",
                plan="vip",
                billing_cycle=active_grant.billing_cycle,
                status="active",
                unlimited_usage=True,
                allowed_entitlements=set(PLAN_ENTITLEMENTS[PlanCode.vip.value]),
                allowed_providers=self._vip_allowed_providers(),
                current_period_end=active_grant.ends_at,
                source=active_grant.source,
            )

        active_subscription = await self._active_subscription(user.id)
        if active_subscription is not None:
            return MembershipContext(
                user_id=user.id,
                role=user.role,
                tier="vip",
                plan="vip",
                billing_cycle=active_subscription.billing_cycle,
                status=active_subscription.status,
                unlimited_usage=True,
                allowed_entitlements=set(PLAN_ENTITLEMENTS[PlanCode.vip.value]),
                allowed_providers=self._vip_allowed_providers(),
                current_period_end=active_subscription.current_period_end,
                source=active_subscription.source,
            )

        inactive_subscription = await self._latest_vip_subscription(user.id)
        if inactive_subscription is not None:
            return MembershipContext(
                user_id=user.id,
                role=user.role,
                tier="free",
                plan="free",
                billing_cycle=inactive_subscription.billing_cycle,
                status=inactive_subscription.status,
                unlimited_usage=False,
                allowed_entitlements=set(PLAN_ENTITLEMENTS[PlanCode.free.value]),
                allowed_providers=self._free_allowed_providers(),
                current_period_end=inactive_subscription.current_period_end,
                source=inactive_subscription.source,
            )

        return MembershipContext(
            user_id=user.id,
            role=user.role,
            tier="free",
            plan="free",
            billing_cycle=None,
            status="active",
            unlimited_usage=False,
            allowed_entitlements=set(PLAN_ENTITLEMENTS[PlanCode.free.value]),
            allowed_providers=self._free_allowed_providers(),
            current_period_end=None,
            source="free",
        )

    async def snapshot(self, *, user: User) -> MembershipSnapshot:
        context = await self.get_context(user=user)
        quotas = await self._quota_snapshots(context)
        return MembershipSnapshot(
            tier=context.tier,
            plan=context.plan,
            billing_cycle=context.billing_cycle,
            status=context.status,
            unlimited_usage=context.unlimited_usage,
            current_period_end=context.current_period_end,
            source=context.source,
            entitlements=sorted(context.allowed_entitlements),
            allowed_providers=context.allowed_providers,
            quotas=quotas,
        )

    async def ensure_visual_preferences_allowed(self, *, user: User, providers: list[str]) -> None:
        context = await self.get_context(user=user)
        if context.tier in {"vip", "admin"}:
            return
        allowed = set(context.allowed_providers)
        for provider in providers:
            if provider not in allowed:
                required_entitlement = VISUAL_STRATEGY_ENTITLEMENTS.get(provider, provider)
                raise AppError(
                    status_code=403,
                    code="feature_forbidden",
                    detail="当前会员权益不支持该能力，请升级会员。",
                    extra={
                        "provider": provider,
                        "required_entitlement": required_entitlement,
                    },
                )

    async def ensure_entitlement_allowed(
        self,
        *,
        user: User,
        entitlement: str,
        detail: str = "当前会员权益不支持该能力，请升级会员。",
    ) -> MembershipContext:
        context = await self.get_context(user=user)
        if entitlement not in context.allowed_entitlements:
            raise AppError(
                status_code=403,
                code="feature_forbidden",
                detail=detail,
                extra={"required_entitlement": entitlement},
            )
        return context

    async def consume_or_record_usage(
        self,
        *,
        user: User,
        usage_type: str,
        amount: int,
        reason: str,
        run_id: str | None = None,
        provider: str | None = None,
        idempotency_key: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        context = await self.get_context(user=user)
        if context.unlimited_usage:
            await self.record_usage(
                user_id=user.id,
                membership_tier=context.tier,
                usage_type=usage_type,
                amount=amount,
                run_id=run_id,
                provider=provider,
                metadata={"reason": reason, **(metadata or {})},
            )
            return
        await QuotaService(session=self.session).consume_quota(
            user_id=user.id,
            quota_type=usage_type,
            amount=amount,
            run_id=run_id,
            reason=reason,
            idempotency_key=idempotency_key,
        )

    async def record_usage(
        self,
        *,
        user_id: str,
        membership_tier: str,
        usage_type: str,
        amount: int = 1,
        run_id: str | None = None,
        provider: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        self.session.add(
            MembershipUsageEvent(
                id=new_prefixed_id("usage"),
                user_id=user_id,
                membership_tier=membership_tier,
                usage_type=usage_type,
                provider=provider,
                run_id=run_id,
                amount=amount,
                metadata_json=metadata or {},
            )
        )

    async def grant_membership(
        self,
        *,
        user_id: str,
        billing_cycle: str,
        ends_at: datetime | None,
        reason: str,
        actor_user_id: str,
        source: str = "admin_grant",
        source_id: str | None = None,
        metadata: dict | None = None,
    ) -> MembershipGrant:
        user = await self.session.get(User, user_id)
        if user is None:
            raise AppError(status_code=404, code="user_not_found", detail="用户不存在。")
        grant = MembershipGrant(
            id=new_prefixed_id("grant"),
            user_id=user_id,
            plan=PlanCode.vip.value,
            billing_cycle=billing_cycle,
            source=source,
            source_id=source_id,
            starts_at=utc_now(),
            ends_at=ends_at,
            metadata_json=metadata or {},
        )
        self.session.add(grant)
        self.session.add(
            AdminAuditLog(
                id=new_prefixed_id("audit"),
                actor_user_id=actor_user_id,
                action="membership.grant",
                target_type="user",
                target_id=user_id,
                reason=reason,
                before_json=None,
                after_json={
                    "grant_id": grant.id,
                    "plan": PlanCode.vip.value,
                    "billing_cycle": billing_cycle,
                    "ends_at": ends_at.isoformat() if ends_at else None,
                },
                created_at=utc_now(),
            )
        )
        await self.session.commit()
        return grant

    async def revoke_membership_grant(
        self,
        *,
        user_id: str,
        grant_id: str,
        reason: str,
        actor_user_id: str,
    ) -> MembershipGrant:
        grant = await self.session.get(MembershipGrant, grant_id)
        if grant is None or grant.user_id != user_id:
            raise AppError(
                status_code=404,
                code="membership_grant_not_found",
                detail="会员授权不存在。",
            )
        before = {
            "grant_id": grant.id,
            "plan": grant.plan,
            "billing_cycle": grant.billing_cycle,
            "revoked_at": grant.revoked_at.isoformat() if grant.revoked_at else None,
        }
        grant.revoked_at = utc_now()
        grant.revoked_reason = reason
        self.session.add(
            AdminAuditLog(
                id=new_prefixed_id("audit"),
                actor_user_id=actor_user_id,
                action="membership.revoke",
                target_type="user",
                target_id=user_id,
                reason=reason,
                before_json=before,
                after_json={
                    "grant_id": grant.id,
                    "revoked_at": grant.revoked_at.isoformat(),
                    "revoked_reason": reason,
                },
                created_at=utc_now(),
            )
        )
        await self.session.commit()
        return grant

    async def _active_grant(self, user_id: str) -> MembershipGrant | None:
        now = utc_now()
        result = await self.session.execute(
            select(MembershipGrant)
            .where(
                MembershipGrant.user_id == user_id,
                MembershipGrant.plan == PlanCode.vip.value,
                MembershipGrant.revoked_at.is_(None),
                MembershipGrant.starts_at <= now,
                (MembershipGrant.ends_at.is_(None) | (MembershipGrant.ends_at > now)),
            )
            .order_by(MembershipGrant.starts_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _active_subscription(self, user_id: str) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription)
            .where(
                Subscription.user_id == user_id,
                Subscription.plan.in_(VIP_COMPAT_PLANS),
                Subscription.status.in_(ACTIVE_SUBSCRIPTION_STATUSES),
            )
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _latest_vip_subscription(self, user_id: str) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription)
            .where(
                Subscription.user_id == user_id,
                Subscription.plan.in_(VIP_COMPAT_PLANS),
            )
            .order_by(Subscription.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _quota_snapshots(
        self,
        context: MembershipContext,
    ) -> dict[str, MembershipQuotaSnapshot]:
        rows = (
            await self.session.execute(
                select(QuotaBalance).where(
                    QuotaBalance.user_id == context.user_id,
                    QuotaBalance.period == current_period(),
                )
            )
        ).scalars()
        by_type = {row.quota_type: row for row in rows}
        if context.unlimited_usage:
            return {
                quota_type: MembershipQuotaSnapshot(
                    mode="unlimited",
                    period=current_period(),
                    used_value=by_type.get(quota_type).used_value if quota_type in by_type else 0,
                )
                for quota_type in UNLIMITED_QUOTA_TYPES
            }
        return {
            quota_type: MembershipQuotaSnapshot(
                mode="limited",
                period=row.period,
                limit_value=row.limit_value,
                used_value=row.used_value,
                remaining_value=row.remaining_value,
            )
            for quota_type, row in by_type.items()
        }

    def _free_allowed_providers(self) -> list[str]:
        providers = parse_csv(self.settings.free_allowed_image_providers)
        return [provider for provider in providers if provider in ALL_IMAGE_PROVIDERS]

    def _vip_allowed_providers(self) -> list[str]:
        providers = parse_csv(self.settings.vip_allowed_image_providers)
        if not providers:
            return list(ALL_IMAGE_PROVIDERS)
        return [provider for provider in providers if provider in ALL_IMAGE_PROVIDERS]

    def max_asset_slots_for_context(self, context: MembershipContext) -> int:
        if context.tier in {"vip", "admin"}:
            return self.settings.vip_max_asset_slots_per_article
        return self.settings.max_asset_slots_per_article
