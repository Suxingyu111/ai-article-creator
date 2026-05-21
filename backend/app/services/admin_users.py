from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.identifiers import new_prefixed_id
from app.models.auth import AdminAuditLog, AuthSession, UserSecurityEvent
from app.models.base import utc_now
from app.models.billing import MembershipGrant, QuotaBalance, Subscription, UserEntitlement
from app.models.enums import UserRole, UserStatus
from app.models.users import User
from app.schemas.admin import (
    AdminUserDetail,
    AdminUserListItem,
    AdminUserListResponse,
    AdminUserStatusResponse,
)
from app.services.auth import (
    count_active_admins,
    serialize_quota,
    serialize_subscription,
    serialize_user,
)
from app.services.membership import MembershipPolicyService, serialize_grant


class AdminUserService:
    def __init__(self, *, session: AsyncSession, current_user: CurrentUser) -> None:
        self.session = session
        self.current_user = current_user

    async def list_users(self) -> AdminUserListResponse:
        users_result = await self.session.execute(select(User).order_by(User.created_at.desc()))
        users = list(users_result.scalars())
        items: list[AdminUserListItem] = []
        for user in users:
            subscription = await self._subscription(user.id)
            quotas = await self._quota_remaining(user.id)
            membership = await MembershipPolicyService(
                session=self.session,
                settings=get_settings(),
            ).snapshot(user=user)
            grants = await self._membership_grants(user.id)
            items.append(
                AdminUserListItem(
                    **serialize_user(user).model_dump(),
                    subscription=serialize_subscription(subscription),
                    membership=membership,
                    membership_grants=[serialize_grant(grant) for grant in grants],
                    quota_remaining=quotas,
                )
            )
        return AdminUserListResponse(items=items, total=len(items))

    async def get_detail(self, user_id: str) -> AdminUserDetail:
        user = await self._get_user(user_id)
        subscription = await self._subscription(user.id)
        quotas = await self._quotas(user.id)
        entitlements = await self._entitlements(user.id)
        membership = await MembershipPolicyService(
            session=self.session,
            settings=get_settings(),
        ).snapshot(user=user)
        grants = await self._membership_grants(user.id)
        events_result = await self.session.execute(
            select(UserSecurityEvent)
            .where(UserSecurityEvent.user_id == user.id)
            .order_by(UserSecurityEvent.created_at.desc())
            .limit(10)
        )
        return AdminUserDetail(
            user=serialize_user(user),
            subscription=serialize_subscription(subscription),
            membership=membership,
            membership_grants=[serialize_grant(grant) for grant in grants],
            quotas={quota.quota_type: serialize_quota(quota) for quota in quotas},
            entitlements=entitlements,
            recent_security_events=[
                {
                    "id": event.id,
                    "event_type": event.event_type,
                    "created_at": event.created_at.isoformat(),
                }
                for event in events_result.scalars()
            ],
        )

    async def disable_user(self, *, user_id: str, reason: str) -> AdminUserStatusResponse:
        user = await self._get_user(user_id)
        if user.id == self.current_user.id:
            raise AppError(status_code=409, code="self_admin_guard", detail="不能禁用自己的账号。")
        if user.role == UserRole.admin.value and await count_active_admins(self.session) <= 1:
            raise AppError(
                status_code=409,
                code="last_admin_guard",
                detail="不能禁用最后一个可用管理员账号。",
            )
        before = serialize_user(user).model_dump(mode="json")
        user.status = UserStatus.disabled.value
        await self.session.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=utc_now(), revoked_reason="admin_disabled")
        )
        await self._audit(
            action="user.disable",
            target_type="user",
            target_id=user.id,
            reason=reason,
            before=before,
            after={"status": user.status},
        )
        await self.session.commit()
        return AdminUserStatusResponse(id=user.id, email=user.email, status=user.status)

    async def enable_user(self, *, user_id: str, reason: str) -> AdminUserStatusResponse:
        user = await self._get_user(user_id)
        before = serialize_user(user).model_dump(mode="json")
        user.status = UserStatus.active.value
        await self._audit(
            action="user.enable",
            target_type="user",
            target_id=user.id,
            reason=reason,
            before=before,
            after={"status": user.status},
        )
        await self.session.commit()
        return AdminUserStatusResponse(id=user.id, email=user.email, status=user.status)

    async def _get_user(self, user_id: str) -> User:
        user = await self.session.get(User, user_id)
        if user is None:
            raise AppError(status_code=404, code="user_not_found", detail="用户不存在。")
        return user

    async def _subscription(self, user_id: str) -> Subscription | None:
        result = await self.session.execute(
            select(Subscription)
            .where(Subscription.user_id == user_id)
            .order_by(Subscription.created_at.desc())
        )
        return result.scalars().first()

    async def _quotas(self, user_id: str) -> list[QuotaBalance]:
        result = await self.session.execute(
            select(QuotaBalance)
            .where(QuotaBalance.user_id == user_id)
            .order_by(QuotaBalance.quota_type.asc())
        )
        return list(result.scalars())

    async def _quota_remaining(self, user_id: str) -> dict[str, int]:
        return {quota.quota_type: quota.remaining_value for quota in await self._quotas(user_id)}

    async def _entitlements(self, user_id: str) -> list[str]:
        result = await self.session.execute(
            select(UserEntitlement.lookup_key)
            .where(UserEntitlement.user_id == user_id, UserEntitlement.enabled.is_(True))
            .order_by(UserEntitlement.lookup_key.asc())
        )
        return list(result.scalars())

    async def _membership_grants(self, user_id: str) -> list[MembershipGrant]:
        result = await self.session.execute(
            select(MembershipGrant)
            .where(MembershipGrant.user_id == user_id)
            .order_by(MembershipGrant.created_at.desc())
        )
        return list(result.scalars())

    async def _audit(
        self,
        *,
        action: str,
        target_type: str,
        target_id: str,
        reason: str,
        before: dict | None,
        after: dict | None,
    ) -> None:
        self.session.add(
            AdminAuditLog(
                id=new_prefixed_id("audit"),
                actor_user_id=self.current_user.id,
                action=action,
                target_type=target_type,
                target_id=target_id,
                reason=reason,
                before_json=before,
                after_json=after,
                created_at=utc_now(),
            )
        )


async def count_admin_users(session: AsyncSession) -> int:
    result = await session.execute(
        select(func.count(User.id)).where(User.role == UserRole.admin.value)
    )
    return int(result.scalar_one())
