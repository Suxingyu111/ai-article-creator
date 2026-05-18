from dataclasses import dataclass

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str
    role: str


async def get_current_user() -> CurrentUser:
    # 后续接入 JWT/Session 后替换这里；当前用于初始化阶段的单用户开发态。
    return CurrentUser(id="user_dev", email="dev@example.com", role="user")


async def get_db_session(session: AsyncSession = Depends(get_session)) -> AsyncSession:
    return session
