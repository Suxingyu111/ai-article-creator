from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    CurrentUser,
    _is_expired,
    get_current_user,
    get_current_user_model,
    get_db_session,
    get_settings_dependency,
    require_active_user,
    require_csrf,
)
from app.core.config import Settings
from app.core.security import generate_secret_token, hash_token
from app.models.auth import AuthSession
from app.models.base import utc_now
from app.models.users import User
from app.schemas.auth import (
    AuthSessionResponse,
    ChangePasswordRequest,
    GenericMessage,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegisterRequest,
    SessionInfo,
    UpdateMeRequest,
    UserSummary,
)
from app.services.auth import AuthService, csrf_matches, serialize_user

router = APIRouter()


def get_auth_service(
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthService:
    return AuthService(session=session, settings=settings)


@router.post(
    "/register",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    payload: RegisterRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthSessionResponse:
    user, created_session = await service.register(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
    )
    set_auth_cookies(response, settings, created_session.token, created_session.csrf_token)
    return await service.session_payload(user=user, csrf_token=created_session.csrf_token)


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    payload: LoginRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings_dependency),
) -> AuthSessionResponse:
    user, created_session = await service.login(email=payload.email, password=payload.password)
    set_auth_cookies(response, settings, created_session.token, created_session.csrf_token)
    return await service.session_payload(user=user, csrf_token=created_session.csrf_token)


@router.post("/logout", response_model=GenericMessage, dependencies=[Depends(require_csrf)])
async def logout(
    response: Response,
    user_and_session: tuple[User, AuthSession] = Depends(get_current_user_model),
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings_dependency),
) -> GenericMessage:
    _, auth_session = user_and_session
    await service.logout(auth_session=auth_session)
    clear_auth_cookies(response, settings)
    return GenericMessage(message="已退出登录。")


async def optional_user_and_session(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings_dependency),
) -> tuple[User, AuthSession] | None:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        return None
    result = await session.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.session_token_hash == hash_token(token))
    )
    row = result.one_or_none()
    if row is None:
        return None
    auth_session, user = row
    now = utc_now()
    if (
        auth_session.revoked_at is not None
        or _is_expired(auth_session.idle_expires_at, now)
        or _is_expired(auth_session.absolute_expires_at, now)
    ):
        return None
    return user, auth_session


@router.get("/session", response_model=AuthSessionResponse)
async def session_status(
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
    settings: Settings = Depends(get_settings_dependency),
    user_and_session: tuple[User, AuthSession] | None = Depends(optional_user_and_session),
) -> AuthSessionResponse:
    if user_and_session is None:
        return AuthSessionResponse(authenticated=False)
    user, auth_session = user_and_session
    csrf_token = request.cookies.get(settings.csrf_cookie_name)
    if not csrf_matches(
        provided_token=csrf_token,
        session_csrf_hash=auth_session.csrf_token_hash,
    ):
        csrf_token = generate_secret_token()
        auth_session.csrf_token_hash = hash_token(csrf_token)
        await service.session.commit()
        set_csrf_cookie(response, settings, csrf_token)
    return await service.session_payload(user=user, csrf_token=csrf_token)


@router.post("/forgot-password", response_model=GenericMessage)
async def forgot_password(_: PasswordResetRequest) -> GenericMessage:
    return GenericMessage(message="如果邮箱存在，系统会发送密码重置邮件。")


@router.post("/reset-password", response_model=GenericMessage)
async def reset_password(_: PasswordResetConfirmRequest) -> GenericMessage:
    return GenericMessage(message="密码重置流程已接收。")


@router.get("/me", response_model=AuthSessionResponse)
async def me(
    service: AuthService = Depends(get_auth_service),
    user: User = Depends(require_active_user),
) -> AuthSessionResponse:
    return await service.session_payload(user=user)


@router.patch("/me", response_model=UserSummary, dependencies=[Depends(require_csrf)])
async def update_me(
    payload: UpdateMeRequest,
    service: AuthService = Depends(get_auth_service),
    user: User = Depends(require_active_user),
) -> UserSummary:
    updated = await service.update_me(user=user, values=payload.model_dump(exclude_unset=True))
    return serialize_user(updated)


@router.post(
    "/me/change-password",
    response_model=GenericMessage,
    dependencies=[Depends(require_csrf)],
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: CurrentUser = Depends(get_current_user),
    user: User = Depends(require_active_user),
    service: AuthService = Depends(get_auth_service),
) -> GenericMessage:
    await service.change_password(
        user=user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        keep_session_id=current_user.session_id,
    )
    return GenericMessage(message="密码已更新。")


@router.get("/me/sessions", response_model=list[SessionInfo])
async def list_sessions(
    current_user: CurrentUser = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> list[SessionInfo]:
    sessions = await service.list_sessions(user_id=current_user.id)
    return [
        SessionInfo(
            id=item.id,
            created_at=item.created_at,
            last_seen_at=item.last_seen_at,
            idle_expires_at=item.idle_expires_at,
            absolute_expires_at=item.absolute_expires_at,
            current=item.id == current_user.session_id,
        )
        for item in sessions
    ]


@router.delete(
    "/me/sessions/{session_id}",
    response_model=GenericMessage,
    dependencies=[Depends(require_csrf)],
)
async def revoke_session(
    session_id: str,
    current_user: CurrentUser = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
) -> GenericMessage:
    await service.revoke_session(user_id=current_user.id, session_id=session_id)
    return GenericMessage(message="登录设备已撤销。")


def set_auth_cookies(
    response: Response,
    settings: Settings,
    session_token: str,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    set_csrf_cookie(response, settings, csrf_token)


def set_csrf_cookie(
    response: Response,
    settings: Settings,
    csrf_token: str,
) -> None:
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")
