import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.core.settings import get_settings
from app.models import RefreshToken, User
from app.services import audit as audit_service

DEFAULT_ROLE = "VIEWER"

# Verified against when no account matches, so a missing email costs the same time as a wrong
# password. Without it, login timing tells an attacker which addresses are registered.
_DUMMY_HASH = hash_password("not-a-real-password")


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    # SQLite hands back naive datetimes, so comparisons would raise without this.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def register(session: Session, email: str, password: str) -> User:
    user = User(
        email=email.lower(),
        password_hash=hash_password(password),
        role=DEFAULT_ROLE,
        is_active=True,
    )
    session.add(user)
    try:
        session.flush()
        audit_service.record(session, user, "auth.register", "user", user.id, {"email": user.email})
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ServiceError(
            "EMAIL_TAKEN", "an account with that email already exists", 409, "email"
        ) from exc
    session.refresh(user)
    return user


def _issue_tokens(session: Session, user: User) -> tuple[str, str]:
    settings = get_settings()
    raw = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw),
            expires_at=_now() + timedelta(days=settings.refresh_token_days),
        )
    )
    session.commit()
    return create_access_token(str(user.id), user.role), raw


def login(session: Session, email: str, password: str) -> tuple[User, str, str]:
    user = session.scalar(select(User).where(User.email == email.lower()))
    candidate_hash = user.password_hash if user is not None else _DUMMY_HASH
    matches = verify_password(password, candidate_hash)
    if user is None or not matches:
        audit_service.record(
            session,
            None,
            "auth.login_failed",
            "user",
            "",
            {"email": email.lower()[:255]},
        )
        session.commit()
        raise ServiceError("INVALID_CREDENTIALS", "email or password is incorrect", 401)
    if not user.is_active:
        # 403, not 401: they proved who they are and are not permitted to sign in.
        raise ServiceError("ACCOUNT_INACTIVE", "this account is disabled", 403)
    access, refresh = _issue_tokens(session, user)
    audit_service.record(session, user, "auth.login", "user", user.id, {"email": user.email})
    session.commit()
    return user, access, refresh


def rotate(session: Session, raw_refresh: str) -> tuple[User, str, str]:
    # Row lock: two concurrent refreshes of one token must not both succeed.
    stored = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(raw_refresh))
        .with_for_update()
    )
    if stored is None or stored.revoked_at is not None:
        raise ServiceError("INVALID_REFRESH", "the refresh token is not valid", 401)
    if _aware(stored.expires_at) <= _now():
        raise ServiceError("INVALID_REFRESH", "the refresh token has expired", 401)
    user = session.get(User, stored.user_id)
    if user is None:
        raise ServiceError("INVALID_REFRESH", "the refresh token is not valid", 401)
    if not user.is_active:
        raise ServiceError("ACCOUNT_INACTIVE", "this account is disabled", 403)
    # Rotation: the presented token dies in the same transaction that replaces it.
    stored.revoked_at = _now()
    session.commit()
    access, refresh = _issue_tokens(session, user)
    audit_service.record(session, user, "auth.refresh", "user", user.id, {"email": user.email})
    session.commit()
    return user, access, refresh


def revoke(session: Session, raw_refresh: str) -> None:
    stored = session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_refresh))
    )
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = _now()
        audit_service.record(
            session, session.get(User, stored.user_id), "auth.logout", "user", stored.user_id
        )
        session.commit()


def user_from_access_token(session: Session, token: str) -> User:
    payload = decode_access_token(token)
    if payload is None:
        raise ServiceError("UNAUTHENTICATED", "a valid session is required", 401)
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise ServiceError("UNAUTHENTICATED", "a valid session is required", 401) from exc
    user = session.get(User, user_id)
    if user is None:
        raise ServiceError("UNAUTHENTICATED", "a valid session is required", 401)
    if not user.is_active:
        raise ServiceError("ACCOUNT_INACTIVE", "this account is disabled", 403)
    return user
