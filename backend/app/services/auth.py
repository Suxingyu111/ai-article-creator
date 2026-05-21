from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.core.security import (
    constant_time_equal,
    generate_secret_token,
    hash_password,
    hash_token,
    normalize_email,
    verify_password,
)
from app.models.auth import AdminAuditLog, AuthSession, UserSecurityEvent
from app.models.base import utc_now
from app.models.billing import QuotaBalance, QuotaTransaction, Subscription, UserEntitlement
from app.models.enums import PlanCode, SubscriptionStatus, UserRole, UserStatus
from app.models.users import User
from app.schemas.auth import (
    AuthSessionResponse,
    QuotaSummary,
    SubscriptionSummary,
    UserSummary,
)

FREE_ENTITLEMENTS = [
    "basic_export",
    "basic_image_sources",
    "stock_search",
    "pexels_search",
    "openverse_search",
    "mermaid",
    "iconify",
    "svg",
]
VIP_ENTITLEMENTS = [
    *FREE_ENTITLEMENTS,
    "advanced_export",
    "meme_search",
    "ai_image_generation",
    "ai_edit_assistant",
    "asset_pack_export",
    "priority_queue",
    "unsplash_search",
    "pixabay_search",
    "nano_banana",
    "openai_image",
    "giphy",
    "imgflip",
    "local_meme_template",
]

PLAN_ENTITLEMENTS: dict[str, list[str]] = {
    PlanCode.free.value: FREE_ENTITLEMENTS,
    PlanCode.vip.value: VIP_ENTITLEMENTS,
    PlanCode.pro.value: VIP_ENTITLEMENTS,
    PlanCode.premium.value: VIP_ENTITLEMENTS,
}

PLAN_QUOTAS: dict[str, dict[str, int]] = {
    PlanCode.free.value: {
        "article_generation": 5,
        "ai_image_generation": 0,
        "stock_search": 20,
        "advanced_export": 0,
        "ai_edit_assistant": 0,
    },
    PlanCode.vip.value: {
        "article_generation": 0,
        "ai_image_generation": 0,
        "stock_search": 0,
        "advanced_export": 0,
        "ai_edit_assistant": 0,
    },
}
PLAN_QUOTAS[PlanCode.pro.value] = PLAN_QUOTAS[PlanCode.vip.value]
PLAN_QUOTAS[PlanCode.premium.value] = PLAN_QUOTAS[PlanCode.vip.value]

VISUAL_STRATEGY_ENTITLEMENTS = {
    "pexels": "pexels_search",
    "unsplash": "stock_search",
    "pixabay": "stock_search",
    "openverse": "stock_search",
    "mermaid": "mermaid",
    "iconify": "iconify",
    "local_meme_template": "meme_search",
    "imgflip": "meme_search",
    "bing_meme": "meme_search",
    "giphy": "meme_search",
    "svg": "svg",
    "nano_banana": "ai_image_generation",
    "openai_image": "ai_image_generation",
}


@dataclass(frozen=True)
class CreatedSession:
    token: str
    csrf_token: str
    session: AuthSession


def current_period() -> str:
    now = utc_now()
    return f"{now.year:04d}-{now.month:02d}"


def serialize_user(user: User) -> UserSummary:
    return UserSummary(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=UserRole(user.role),
        status=UserStatus(user.status),
        avatar_url=user.avatar_url,
        locale=user.locale,
        timezone=user.timezone,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


def serialize_subscription(subscription: Subscription | None) -> SubscriptionSummary | None:
    if subscription is None:
        return None
    return SubscriptionSummary(
        plan=PlanCode(subscription.plan),
        status=SubscriptionStatus(subscription.status),
        billing_cycle=subscription.billing_cycle,
        current_period_start=subscription.current_period_start,
        current_period_end=subscription.current_period_end,
    )


def serialize_quota(balance: QuotaBalance) -> QuotaSummary:
    return QuotaSummary(
        quota_type=balance.quota_type,
        period=balance.period,
        limit_value=balance.limit_value,
        used_value=balance.used_value,
        remaining_value=balance.remaining_value,
    )


class AuthService:
    def __init__(self, *, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
    ) -> tuple[User, CreatedSession]:
        email = normalize_email(email)
        await self._validate_email_available(email)
        role = (
            UserRole.admin.value
            if self.settings.bootstrap_admin_email
            and email == normalize_email(self.settings.bootstrap_admin_email)
            else UserRole.user.value
        )
        now = utc_now()
        user = User(
            id=new_prefixed_id("user"),
            email=email,
            password_hash=hash_password(password),
            display_name=display_name,
            role=role,
            status=UserStatus.active.value,
            password_changed_at=now,
            last_login_at=now,
        )
        self.session.add(user)
        await self.session.flush()
        await self.initialize_plan(user_id=user.id, plan=PlanCode.free.value)
        created_session = self.create_session_for_user(user)
        self.session.add(created_session.session)
        self.record_security_event(user_id=user.id, event_type="register_succeeded")
        await self.session.commit()
        return user, created_session

    async def login(self, *, email: str, password: str) -> tuple[User, CreatedSession]:
        email = normalize_email(email)
        result = await self.session.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
        if user is None:
            self.record_security_event(
                user_id=None,
                event_type="login_failed",
                metadata={"email": email},
            )
            await self.session.commit()
            self._raise_invalid_credentials()
        if user.status != UserStatus.active.value:
            raise AppError(
                status_code=403,
                code="account_disabled",
                detail="账号当前不可用，请联系管理员。",
            )
        now = utc_now()
        if user.locked_until and user.locked_until > now:
            raise AppError(
                status_code=403,
                code="account_locked",
                detail="账号暂时锁定，请稍后再试。",
            )
        if not verify_password(password, user.password_hash):
            user.failed_login_count += 1
            if user.failed_login_count >= 5:
                user.locked_until = now + timedelta(minutes=10)
            self.record_security_event(user_id=user.id, event_type="login_failed")
            await self.session.commit()
            self._raise_invalid_credentials()
        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now
        created_session = self.create_session_for_user(user)
        self.session.add(created_session.session)
        self.record_security_event(user_id=user.id, event_type="login_succeeded")
        await self.session.commit()
        return user, created_session

    async def logout(self, *, auth_session: AuthSession) -> None:
        auth_session.revoked_at = utc_now()
        auth_session.revoked_reason = "user_logout"
        self.record_security_event(user_id=auth_session.user_id, event_type="logout")
        await self.session.commit()

    async def revoke_other_sessions(
        self,
        *,
        user_id: str,
        keep_session_id: str | None = None,
    ) -> None:
        statement = (
            update(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=utc_now(), revoked_reason="security_change")
        )
        if keep_session_id:
            statement = statement.where(AuthSession.id != keep_session_id)
        await self.session.execute(statement)

    def create_session_for_user(self, user: User) -> CreatedSession:
        now = utc_now()
        token = generate_secret_token()
        csrf_token = generate_secret_token()
        absolute_hours = (
            self.settings.admin_session_absolute_hours
            if user.role == UserRole.admin.value
            else self.settings.session_absolute_hours
        )
        auth_session = AuthSession(
            id=new_prefixed_id("session"),
            user_id=user.id,
            session_token_hash=hash_token(token),
            csrf_token_hash=hash_token(csrf_token),
            created_at=now,
            last_seen_at=now,
            idle_expires_at=now + timedelta(minutes=self.settings.session_idle_minutes),
            absolute_expires_at=now + timedelta(hours=absolute_hours),
        )
        return CreatedSession(token=token, csrf_token=csrf_token, session=auth_session)

    async def session_payload(
        self,
        *,
        user: User | None,
        csrf_token: str | None = None,
    ) -> AuthSessionResponse:
        if user is None:
            return AuthSessionResponse(authenticated=False)
        subscription = await self.get_subscription(user.id)
        entitlements = await self.list_entitlements(user.id)
        quotas = await self.list_quotas(user.id)
        return AuthSessionResponse(
            authenticated=True,
            user=serialize_user(user),
            subscription=serialize_subscription(subscription),
            entitlements=entitlements,
            quotas={quota.quota_type: serialize_quota(quota) for quota in quotas},
            csrf_token=csrf_token,
        )

    async def get_subscription(self, user_id: str) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription)
            .where(Subscription.user_id == user_id)
            .order_by(Subscription.created_at.desc())
        )
        return result.scalars().first()

    async def list_entitlements(self, user_id: str) -> list[str]:
        result = await self.session.execute(
            select(UserEntitlement.lookup_key)
            .where(UserEntitlement.user_id == user_id, UserEntitlement.enabled.is_(True))
            .order_by(UserEntitlement.lookup_key.asc())
        )
        return list(result.scalars())

    async def list_quotas(self, user_id: str) -> list[QuotaBalance]:
        result = await self.session.execute(
            select(QuotaBalance)
            .where(QuotaBalance.user_id == user_id, QuotaBalance.period == current_period())
            .order_by(QuotaBalance.quota_type.asc())
        )
        return list(result.scalars())

    async def initialize_plan(self, *, user_id: str, plan: str) -> None:
        subscription = Subscription(
            id=new_prefixed_id("sub"),
            user_id=user_id,
            plan=plan,
            status=SubscriptionStatus.active.value,
        )
        self.session.add(subscription)
        for lookup_key in PLAN_ENTITLEMENTS[plan]:
            self.session.add(
                UserEntitlement(
                    id=new_prefixed_id("ent"),
                    user_id=user_id,
                    lookup_key=lookup_key,
                    enabled=True,
                    source="internal",
                )
            )
        period = current_period()
        for quota_type, limit_value in self._plan_quotas(plan).items():
            self.session.add(
                QuotaBalance(
                    id=new_prefixed_id("quota"),
                    user_id=user_id,
                    quota_type=quota_type,
                    period=period,
                    limit_value=limit_value,
                    used_value=0,
                    remaining_value=limit_value,
                )
            )

    def _plan_quotas(self, plan: str) -> dict[str, int]:
        quotas = dict(PLAN_QUOTAS[plan])
        if plan == PlanCode.free.value:
            quotas["article_generation"] = self.settings.free_article_generation_limit
            quotas["stock_search"] = self.settings.free_stock_search_limit
        return quotas

    async def update_me(self, *, user: User, values: dict[str, Any]) -> User:
        for field in ("display_name", "avatar_url", "locale", "timezone"):
            if field in values and values[field] is not None:
                setattr(user, field, values[field])
        await self.session.commit()
        return user

    async def change_password(
        self,
        *,
        user: User,
        current_password: str,
        new_password: str,
        keep_session_id: str,
    ) -> None:
        if not verify_password(current_password, user.password_hash):
            raise AppError(status_code=401, code="invalid_credentials", detail="账号或凭据不正确。")
        user.password_hash = hash_password(new_password)
        user.password_changed_at = utc_now()
        await self.revoke_other_sessions(user_id=user.id, keep_session_id=keep_session_id)
        self.record_security_event(user_id=user.id, event_type="password_changed")
        await self.session.commit()

    async def list_sessions(self, *, user_id: str) -> list[AuthSession]:
        result = await self.session.execute(
            select(AuthSession)
            .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
            .order_by(AuthSession.last_seen_at.desc())
        )
        return list(result.scalars())

    async def revoke_session(self, *, user_id: str, session_id: str) -> None:
        auth_session = await self.session.get(AuthSession, session_id)
        if auth_session is None or auth_session.user_id != user_id:
            raise AppError(status_code=404, code="session_not_found", detail="登录设备不存在。")
        auth_session.revoked_at = utc_now()
        auth_session.revoked_reason = "user_revoke"
        self.record_security_event(user_id=user_id, event_type="session_revoked")
        await self.session.commit()

    def record_security_event(
        self,
        *,
        user_id: str | None,
        event_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.session.add(
            UserSecurityEvent(
                id=new_prefixed_id("sec_evt"),
                user_id=user_id,
                event_type=event_type,
                metadata_json=metadata or {},
                created_at=utc_now(),
            )
        )

    async def _validate_email_available(self, email: str) -> None:
        result = await self.session.execute(select(User.id).where(User.email == email))
        if result.scalar_one_or_none() is not None:
            raise AppError(
                status_code=409,
                code="email_already_registered",
                detail="该邮箱已注册，请直接登录。",
            )

    def _raise_invalid_credentials(self) -> None:
        raise AppError(status_code=401, code="invalid_credentials", detail="账号或凭据不正确。")


class QuotaService:
    def __init__(self, *, session: AsyncSession) -> None:
        self.session = session

    async def ensure_feature_allowed(self, *, user_id: str, lookup_key: str) -> None:
        result = await self.session.execute(
            select(UserEntitlement)
            .where(
                UserEntitlement.user_id == user_id,
                UserEntitlement.lookup_key == lookup_key,
                UserEntitlement.enabled.is_(True),
            )
            .limit(1)
        )
        if result.scalar_one_or_none() is None:
            raise AppError(
                status_code=403,
                code="feature_forbidden",
                detail="当前会员权益不支持该能力，请升级会员。",
                extra={"required_entitlement": lookup_key},
            )

    async def ensure_visual_preferences_allowed(
        self,
        *,
        user_id: str,
        visual_preference: list[str],
    ) -> None:
        for strategy in visual_preference:
            lookup_key = VISUAL_STRATEGY_ENTITLEMENTS.get(strategy)
            if lookup_key:
                await self.ensure_feature_allowed(user_id=user_id, lookup_key=lookup_key)

    async def consume_quota(
        self,
        *,
        user_id: str,
        quota_type: str,
        amount: int,
        reason: str,
        run_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> QuotaBalance:
        balance = await self.get_current_balance(user_id=user_id, quota_type=quota_type)
        if balance.remaining_value < amount:
            raise AppError(
                status_code=403,
                code="quota_insufficient",
                detail="当前会员额度不足，请升级会员或等待下个计费周期。",
                extra={"quota_type": quota_type},
            )
        balance.used_value += amount
        balance.remaining_value -= amount
        self.session.add(
            QuotaTransaction(
                id=new_prefixed_id("qtxn"),
                user_id=user_id,
                quota_type=quota_type,
                amount=-amount,
                run_id=run_id,
                reason=reason,
                idempotency_key=idempotency_key,
            )
        )
        return balance

    async def adjust_quota(
        self,
        *,
        user_id: str,
        quota_type: str,
        amount: int,
        reason: str,
        actor_user_id: str,
    ) -> QuotaBalance:
        balance = await self.get_current_balance(user_id=user_id, quota_type=quota_type)
        before = {
            "limit_value": balance.limit_value,
            "used_value": balance.used_value,
            "remaining_value": balance.remaining_value,
        }
        balance.limit_value += amount
        balance.remaining_value = max(0, balance.remaining_value + amount)
        self.session.add(
            QuotaTransaction(
                id=new_prefixed_id("qtxn"),
                user_id=user_id,
                quota_type=quota_type,
                amount=amount,
                reason=reason,
                idempotency_key=f"admin:{actor_user_id}:{new_prefixed_id('quota_adj')}",
            )
        )
        self.session.add(
            AdminAuditLog(
                id=new_prefixed_id("audit"),
                actor_user_id=actor_user_id,
                action="quota.adjust",
                target_type="quota_balance",
                target_id=user_id,
                reason=reason,
                before_json=before,
                after_json={
                    "limit_value": balance.limit_value,
                    "used_value": balance.used_value,
                    "remaining_value": balance.remaining_value,
                },
                created_at=utc_now(),
            )
        )
        await self.session.commit()
        return balance

    async def get_current_balance(self, *, user_id: str, quota_type: str) -> QuotaBalance:
        result = await self.session.execute(
            select(QuotaBalance).where(
                QuotaBalance.user_id == user_id,
                QuotaBalance.quota_type == quota_type,
                QuotaBalance.period == current_period(),
            )
        )
        balance = result.scalar_one_or_none()
        if balance is None:
            raise AppError(
                status_code=403,
                code="quota_missing",
                detail="当前账号缺少配额记录，请联系管理员。",
                extra={"quota_type": quota_type},
            )
        return balance


def csrf_matches(*, provided_token: str | None, session_csrf_hash: str) -> bool:
    if not provided_token:
        return False
    return constant_time_equal(hash_token(provided_token), session_csrf_hash)


async def count_active_admins(session: AsyncSession) -> int:
    result = await session.execute(
        select(func.count(User.id)).where(
            User.role == UserRole.admin.value,
            User.status == UserStatus.active.value,
        )
    )
    return int(result.scalar_one())
