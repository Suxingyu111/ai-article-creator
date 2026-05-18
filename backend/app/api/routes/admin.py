from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, get_db_session, require_admin, require_csrf
from app.models.auth import AdminAuditLog
from app.schemas.admin import (
    AdminAuditLogListResponse,
    AdminAuditLogRead,
    AdminQuotaAdjustmentRequest,
    AdminQuotaAdjustmentResponse,
    AdminReasonRequest,
    AdminUserDetail,
    AdminUserListResponse,
    AdminUserStatusResponse,
)
from app.services.admin_users import AdminUserService
from app.services.auth import QuotaService, serialize_quota

router = APIRouter()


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
