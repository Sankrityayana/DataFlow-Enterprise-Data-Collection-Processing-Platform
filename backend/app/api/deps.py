import secrets

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.database.session import get_session
from app.models import User
from app.services import auth as auth_service

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise ServiceError("UNAUTHENTICATED", "a valid session is required", 401)
    return auth_service.user_from_access_token(session, token)


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ServiceError("FORBIDDEN", "this action is not permitted for your role", 403)
        return user

    return dependency


def csrf_protect(request: Request) -> None:
    # Double submit: another origin can send the cookie, but cannot read it to fill the header.
    if request.method in SAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise ServiceError("CSRF_FAILED", "the request is missing a valid CSRF token", 403)
