from datetime import datetime

import redis.asyncio as redis
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    get_db_session,
    get_settings_dependency,
    require_admin,
    require_csrf,
)
from app.core.config import Settings
from app.models.auth import AdminAuditLog
from app.models.billing import MembershipUsageEvent
from app.models.stripe import StripeEvent
from app.models.users import User
from app.schemas.admin import (
    AdminAuditLogListResponse,
    AdminAuditLogRead,
    AdminMembershipUsageEventRead,
    AdminMembershipUsageResponse,
    AdminMembershipUsageSummaryItem,
    AdminQuotaAdjustmentRequest,
    AdminQuotaAdjustmentResponse,
    AdminReasonRequest,
    AdminStripeWebhookFailureListResponse,
    AdminStripeWebhookFailureRead,
    AdminUserDetail,
    AdminUserListResponse,
    AdminUserStatusResponse,
)
from app.schemas.agent_execution_logs import AgentMetricsResponse
from app.schemas.billing import (
    AdminMembershipGrantResponse,
    MembershipGrantRequest,
    MembershipGrantRevokeRequest,
)
from app.services.admin_users import AdminUserService
from app.services.agent_execution_logs import AgentMetricsService
from app.services.auth import QuotaService, serialize_quota
from app.services.membership import MembershipPolicyService, serialize_grant

router = APIRouter()


class RedisMetricsCache:
    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url

    async def get(self, key: str) -> str | None:
        client = redis.from_url(self.redis_url, decode_responses=True)
        try:
            return await client.get(key)
        finally:
            await client.aclose()

    async def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        client = redis.from_url(self.redis_url, decode_responses=True)
        try:
            await client.setex(key, ttl_seconds, value)
        finally:
            await client.aclose()

    async def ttl(self, key: str) -> int | None:
        client = redis.from_url(self.redis_url, decode_responses=True)
        try:
            value = await client.ttl(key)
        finally:
            await client.aclose()
        return int(value) if value is not None else None


def get_agent_metrics_cache(
    settings: Settings = Depends(get_settings_dependency),
) -> RedisMetricsCache:
    return RedisMetricsCache(settings.redis_url)


def get_admin_user_service(
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(require_admin),
) -> AdminUserService:
    return AdminUserService(session=session, current_user=current_user)


@router.get("/users", response_model=AdminUserListResponse)
async def list_users(
    service: AdminUserService = Depends(get_admin_user_service),
) -> AdminUserListResponse:
    return await service.list_users()


@router.get("/users/{user_id}", response_model=AdminUserDetail)
async def get_user_detail(
    user_id: str,
    service: AdminUserService = Depends(get_admin_user_service),
) -> AdminUserDetail:
    return await service.get_detail(user_id)


@router.post(
    "/users/{user_id}/disable",
    response_model=AdminUserStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def disable_user(
    user_id: str,
    payload: AdminReasonRequest,
    service: AdminUserService = Depends(get_admin_user_service),
) -> AdminUserStatusResponse:
    return await service.disable_user(user_id=user_id, reason=payload.reason)


@router.post(
    "/users/{user_id}/enable",
    response_model=AdminUserStatusResponse,
    dependencies=[Depends(require_csrf)],
)
async def enable_user(
    user_id: str,
    payload: AdminReasonRequest,
    service: AdminUserService = Depends(get_admin_user_service),
) -> AdminUserStatusResponse:
    return await service.enable_user(user_id=user_id, reason=payload.reason)


@router.post(
    "/users/{user_id}/quota-adjustments",
    response_model=AdminQuotaAdjustmentResponse,
    dependencies=[Depends(require_csrf)],
)
async def adjust_quota(
    user_id: str,
    payload: AdminQuotaAdjustmentRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(require_admin),
) -> AdminQuotaAdjustmentResponse:
    service = QuotaService(session=session)
    balance = await service.adjust_quota(
        user_id=user_id,
        quota_type=payload.quota_type,
        amount=payload.amount,
        reason=payload.reason,
        actor_user_id=current_user.id,
    )
    return AdminQuotaAdjustmentResponse(user_id=user_id, balance=serialize_quota(balance))


@router.post(
    "/users/{user_id}/membership-grants",
    response_model=AdminMembershipGrantResponse,
    dependencies=[Depends(require_csrf)],
)
async def grant_membership(
    user_id: str,
    payload: MembershipGrantRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(require_admin),
    settings: Settings = Depends(get_settings_dependency),
) -> AdminMembershipGrantResponse:
    service = MembershipPolicyService(session=session, settings=settings)
    grant = await service.grant_membership(
        user_id=user_id,
        billing_cycle=payload.billing_cycle,
        ends_at=payload.ends_at,
        reason=payload.reason,
        actor_user_id=current_user.id,
    )
    user = await session.get(User, user_id)
    membership = await service.snapshot(user=user)
    return AdminMembershipGrantResponse(
        user_id=user_id,
        grant=serialize_grant(grant),
        membership=membership,
    )


@router.post(
    "/users/{user_id}/membership-grants/{grant_id}/revoke",
    response_model=AdminMembershipGrantResponse,
    dependencies=[Depends(require_csrf)],
)
async def revoke_membership_grant(
    user_id: str,
    grant_id: str,
    payload: MembershipGrantRevokeRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: CurrentUser = Depends(require_admin),
    settings: Settings = Depends(get_settings_dependency),
) -> AdminMembershipGrantResponse:
    service = MembershipPolicyService(session=session, settings=settings)
    grant = await service.revoke_membership_grant(
        user_id=user_id,
        grant_id=grant_id,
        reason=payload.reason,
        actor_user_id=current_user.id,
    )
    user = await session.get(User, user_id)
    membership = await service.snapshot(user=user)
    return AdminMembershipGrantResponse(
        user_id=user_id,
        grant=serialize_grant(grant),
        membership=membership,
    )


@router.get("/audit-logs", response_model=AdminAuditLogListResponse)
async def list_audit_logs(
    session: AsyncSession = Depends(get_db_session),
    _: CurrentUser = Depends(require_admin),
) -> AdminAuditLogListResponse:
    result = await session.execute(select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()))
    items = [
        AdminAuditLogRead(
            id=item.id,
            actor_user_id=item.actor_user_id,
            action=item.action,
            target_type=item.target_type,
            target_id=item.target_id,
            reason=item.reason,
            created_at=item.created_at,
        )
        for item in result.scalars()
    ]
    return AdminAuditLogListResponse(items=items, total=len(items))


@router.get("/membership-usage", response_model=AdminMembershipUsageResponse)
async def membership_usage_summary(
    session: AsyncSession = Depends(get_db_session),
    _: CurrentUser = Depends(require_admin),
) -> AdminMembershipUsageResponse:
    summary_rows = (
        await session.execute(
            select(
                MembershipUsageEvent.membership_tier,
                MembershipUsageEvent.usage_type,
                MembershipUsageEvent.provider,
                func.sum(MembershipUsageEvent.amount),
                func.sum(MembershipUsageEvent.estimated_cost_usd),
            )
            .group_by(
                MembershipUsageEvent.membership_tier,
                MembershipUsageEvent.usage_type,
                MembershipUsageEvent.provider,
            )
            .order_by(MembershipUsageEvent.usage_type.asc())
        )
    ).all()
    recent_events = (
        await session.execute(
            select(MembershipUsageEvent).order_by(MembershipUsageEvent.created_at.desc()).limit(50)
        )
    ).scalars()
    return AdminMembershipUsageResponse(
        summary=[
            AdminMembershipUsageSummaryItem(
                membership_tier=tier,
                usage_type=usage_type,
                provider=provider,
                amount=int(amount or 0),
                estimated_cost_usd=float(estimated_cost) if estimated_cost is not None else None,
            )
            for tier, usage_type, provider, amount, estimated_cost in summary_rows
        ],
        recent_events=[
            AdminMembershipUsageEventRead(
                id=item.id,
                user_id=item.user_id,
                membership_tier=item.membership_tier,
                usage_type=item.usage_type,
                provider=item.provider,
                run_id=item.run_id,
                amount=item.amount,
                estimated_cost_usd=(
                    float(item.estimated_cost_usd)
                    if item.estimated_cost_usd is not None
                    else None
                ),
                created_at=item.created_at,
            )
            for item in recent_events
        ],
    )


@router.get("/agent-metrics", response_model=AgentMetricsResponse)
async def agent_metrics(
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    agent_name: str | None = Query(default=None),
    status: str | None = Query(default=None),
    granularity: str = Query(default="none"),
    refresh: bool = Query(default=False),
    session: AsyncSession = Depends(get_db_session),
    _: CurrentUser = Depends(require_admin),
    settings: Settings = Depends(get_settings_dependency),
    cache: RedisMetricsCache = Depends(get_agent_metrics_cache),
) -> AgentMetricsResponse:
    service = AgentMetricsService(session=session, settings=settings, cache=cache)
    return await service.get_metrics(
        from_time=from_time,
        to_time=to_time,
        agent_name=agent_name,
        status=status,
        granularity=granularity,
        refresh=refresh,
    )


@router.get("/stripe/webhook-failures", response_model=AdminStripeWebhookFailureListResponse)
async def stripe_webhook_failures(
    session: AsyncSession = Depends(get_db_session),
    _: CurrentUser = Depends(require_admin),
) -> AdminStripeWebhookFailureListResponse:
    failures = (
        await session.execute(
            select(StripeEvent)
            .where(
                StripeEvent.processed.is_(False),
                StripeEvent.error_message.is_not(None),
            )
            .order_by(StripeEvent.updated_at.desc())
            .limit(100)
        )
    ).scalars()
    items = [
        AdminStripeWebhookFailureRead(
            id=item.id,
            event_type=item.event_type,
            error_message=item.error_message,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )
        for item in failures
    ]
    return AdminStripeWebhookFailureListResponse(items=items, total=len(items))
