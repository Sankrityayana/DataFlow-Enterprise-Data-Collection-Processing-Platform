from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    REFRESH_COOKIE,
    csrf_protect,
    current_user,
)
from app.core.envelope import success
from app.core.exceptions import ServiceError
from app.core.ratelimit import LOGIN_LIMITER
from app.core.security import new_csrf_token
from app.core.settings import get_settings
from app.database.session import get_session
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, UserResponse
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _present(user: User) -> dict:
    return UserResponse(
        id=user.id, email=user.email, role=user.role, is_active=user.is_active
    ).model_dump(mode="json")


def _set_session_cookies(response: Response, access: str, refresh: str) -> None:
    settings = get_settings()
    secure = settings.app_env == "production"
    refresh_age = settings.refresh_token_days * 86400
    response.set_cookie(
        ACCESS_COOKIE,
        access,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=settings.access_token_minutes * 60,
    )
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=refresh_age,
    )
    # Readable on purpose: the client must echo it in a header.
    response.set_cookie(
        CSRF_COOKIE,
        new_csrf_token(),
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
        max_age=refresh_age,
    )


def _clear_cookies(response: Response) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/")


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, session: Session = Depends(get_session)) -> dict:
    user = auth_service.register(session, payload.email, payload.password)
    return success(_present(user), "account created")


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
) -> dict:
    client = request.client.host if request.client else "unknown"
    key = f"{payload.email.lower()}:{client}"
    if not LOGIN_LIMITER.allow(key):
        raise ServiceError("RATE_LIMITED", "too many sign-in attempts, try again later", 429)
    user, access, refresh = auth_service.login(session, payload.email, payload.password)
    _set_session_cookies(response, access, refresh)
    return success(_present(user), "signed in")


@router.post("/refresh", dependencies=[Depends(csrf_protect)])
def refresh(request: Request, response: Response, session: Session = Depends(get_session)) -> dict:
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise ServiceError("INVALID_REFRESH", "the refresh token is not valid", 401)
    user, access, refresh_token = auth_service.rotate(session, raw)
    _set_session_cookies(response, access, refresh_token)
    return success(_present(user), "session refreshed")


@router.post("/logout", dependencies=[Depends(csrf_protect)])
def logout(request: Request, response: Response, session: Session = Depends(get_session)) -> dict:
    raw = request.cookies.get(REFRESH_COOKIE)
    if raw:
        auth_service.revoke(session, raw)
    _clear_cookies(response)
    return success(None, "signed out")


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return success(_present(user))
