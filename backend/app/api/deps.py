from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import AppError
from app.core.security import hash_token
from app.models.auth import AuthSession
from app.models.base import utc_now
from app.models.enums import UserRole, UserStatus
from app.models.users import User
from app.services.auth import csrf_matches


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str
    role: str
    status: str
    display_name: str | None
    session_id: str
    csrf_token_hash: str


async def get_db_session(session: AsyncSession = Depends(get_session)) -> AsyncSession:
    return session


async def get_settings_dependency() -> Settings:
    return get_settings()


async def get_current_user_model(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> tuple[User, AuthSession]:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
    token_hash = hash_token(token)
    now = utc_now()
    result = await session.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.session_token_hash == token_hash)
    )
    row = result.one_or_none()
    if row is None:
        raise AppError(status_code=401, code="unauthenticated", detail="请先登录。")
    auth_session, user = row
    if auth_session.revoked_at is not None:
        raise AppError(status_code=401, code="session_expired", detail="登录状态已失效。")
    if _is_expired(auth_session.idle_expires_at, now) or _is_expired(
        auth_session.absolute_expires_at,
        now,
    ):
        auth_session.revoked_at = now
        auth_session.revoked_reason = "expired"
        await session.commit()
        raise AppError(status_code=401, code="session_expired", detail="登录状态已过期。")
    if user.status != UserStatus.active.value:
        raise AppError(status_code=403, code="account_disabled", detail="账号当前不可用。")
    auth_session.last_seen_at = now
    return user, auth_session


async def get_current_user(
    user_and_session: tuple[User, AuthSession] = Depends(get_current_user_model),
) -> CurrentUser:
    user, auth_session = user_and_session
    return CurrentUser(
        id=user.id,
        email=user.email,
        role=user.role,
        status=user.status,
        display_name=user.display_name,
        session_id=auth_session.id,
        csrf_token_hash=auth_session.csrf_token_hash,
    )


def _is_expired(expires_at: datetime, now: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= now


async def require_active_user(
    user_and_session: tuple[User, AuthSession] = Depends(get_current_user_model),
) -> User:
    user, _ = user_and_session
    if user.status != UserStatus.active.value:
        raise AppError(status_code=403, code="account_disabled", detail="账号当前不可用。")
    return user


async def require_admin(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if current_user.role != UserRole.admin.value:
        raise AppError(
            status_code=403,
            code="forbidden",
            detail="当前账号没有访问管理后台的权限。",
        )
    return current_user


async def require_csrf(
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
) -> None:
    if not csrf_matches(
        provided_token=request.headers.get("X-CSRF-Token"),
        session_csrf_hash=current_user.csrf_token_hash,
    ):
        raise AppError(
            status_code=403,
            code="csrf_failed",
            detail="请求安全校验失败，请刷新后重试。",
        )
