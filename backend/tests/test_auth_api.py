from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.session import get_session_factory
from app.main import create_app
from app.models import RefreshToken, User
from app.services import auth as auth_service

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def register(client, email="person@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/register", json={"email": email, "password": password})


def login(client, email="person@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def csrf(client) -> str:
    return client.cookies.get("csrf_token")


def test_register_returns_the_user_without_the_hash(client):
    response = register(client)
    assert response.status_code == 201
    body = response.json()
    assert body["success"] is True
    assert body["data"]["role"] == "VIEWER"
    assert "password_hash" not in response.text
    assert PASSWORD not in response.text


def test_duplicate_email_is_refused(client):
    register(client)
    response = register(client)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "EMAIL_TAKEN"


def test_short_password_is_refused(client):
    response = register(client, password="short")
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "password"


def test_login_sets_httponly_access_and_readable_csrf(client):
    register(client)
    response = login(client)
    assert response.status_code == 200
    access = next(
        c for c in response.headers.get_list("set-cookie") if c.startswith("access_token=")
    )
    csrf_line = next(
        c for c in response.headers.get_list("set-cookie") if c.startswith("csrf_token=")
    )
    # Checked per line: searching the whole header would pass because of the refresh cookie.
    assert "HttpOnly" in access
    assert "HttpOnly" not in csrf_line


def test_wrong_password_is_rejected(client):
    register(client)
    response = login(client, password="not-the-password")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_inactive_account_is_forbidden_not_unauthenticated(client):
    register(client)
    session = get_session_factory()()
    user = session.scalar(select(User).where(User.email == "person@example.com"))
    user.is_active = False
    session.commit()
    session.close()
    response = login(client)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_INACTIVE"


def test_me_requires_a_session(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_returns_the_signed_in_user(client):
    register(client)
    login(client)
    body = client.get("/api/v1/auth/me").json()
    assert body["data"]["email"] == "person@example.com"


def test_refresh_rotates_and_the_old_token_dies(client):
    register(client)
    login(client)
    old = client.cookies.get("refresh_token")
    first = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf(client)})
    assert first.status_code == 200
    assert client.cookies.get("refresh_token") != old

    # Replay the stolen token with a matching CSRF pair, as an attacker holding it would.
    client.cookies.set("refresh_token", old)
    client.cookies.set("csrf_token", "replay")
    assert (
        client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "replay"}).status_code == 401
    )


def test_refresh_without_the_csrf_header_is_refused(client):
    register(client)
    login(client)
    assert client.post("/api/v1/auth/refresh").status_code == 403


def test_refresh_with_a_wrong_csrf_header_is_refused(client):
    register(client)
    login(client)
    response = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "wrong"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


def test_logout_revokes_the_refresh_token(client):
    register(client)
    login(client)
    token = client.cookies.get("refresh_token")
    assert (
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)}).status_code
        == 200
    )

    client.cookies.set("refresh_token", token)
    client.cookies.set("csrf_token", "after-logout")
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "after-logout"})
    assert replay.status_code == 401


def test_six_failures_then_the_next_attempt_is_rate_limited(client):
    register(client)
    for _ in range(6):
        assert login(client, password="wrong-password").status_code == 401
    blocked = login(client)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_a_correct_password_is_still_blocked_during_the_lockout(client):
    register(client)
    for _ in range(6):
        login(client, password="wrong-password")
    assert login(client).status_code == 429


def test_refresh_with_an_unknown_token_is_rejected(client):
    client.cookies.set("refresh_token", "never-issued")
    client.cookies.set("csrf_token", "pair")
    assert client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "pair"}).status_code == 401


def test_refresh_with_an_expired_token_is_rejected(client):
    register(client)
    login(client)
    session = get_session_factory()()
    token = session.scalars(select(RefreshToken)).one()
    token.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    session.close()
    response = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf(client)})
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "the refresh token has expired"


def test_me_with_a_garbage_access_cookie_is_rejected(client):
    client.cookies.set("access_token", "not.a.token")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_with_a_token_for_a_deleted_user_is_rejected(client):
    register(client)
    login(client)
    session = get_session_factory()()
    user = session.scalar(select(User).where(User.email == "person@example.com"))
    session.delete(user)
    session.commit()
    session.close()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_for_a_deactivated_user_is_forbidden(client):
    register(client)
    login(client)
    session = get_session_factory()()
    user = session.scalar(select(User).where(User.email == "person@example.com"))
    user.is_active = False
    session.commit()
    session.close()
    assert client.get("/api/v1/auth/me").status_code == 403


def test_refresh_for_a_missing_user_is_rejected(client):
    from uuid import uuid4

    from app.core.security import hash_refresh_token
    from app.database.session import get_engine

    if get_engine().dialect.name != "sqlite":
        # On Postgres the token is cascaded away with its user, so this state cannot exist.
        pytest.skip("foreign keys are enforced, so the orphan row cannot be written")

    # Inserted directly: a token whose owner no longer exists must not mint a session.
    session = get_session_factory()()
    session.add(
        RefreshToken(
            user_id=uuid4(),
            token_hash=hash_refresh_token("orphaned"),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    session.commit()
    session.close()

    client.cookies.set("refresh_token", "orphaned")
    client.cookies.set("csrf_token", "pair")
    assert client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "pair"}).status_code == 401


def test_refresh_for_a_deactivated_user_is_forbidden(client):
    register(client)
    login(client)
    session = get_session_factory()()
    user = session.scalar(select(User).where(User.email == "person@example.com"))
    user.is_active = False
    session.commit()
    session.close()
    response = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf(client)})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ACCOUNT_INACTIVE"


def test_logout_without_a_refresh_token_is_harmless(client):
    client.cookies.set("csrf_token", "pair")
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "pair"})
    assert response.status_code == 200


def test_logging_out_twice_is_harmless(client):
    register(client)
    login(client)
    assert (
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)}).status_code
        == 200
    )
    client.cookies.set("csrf_token", "again")
    assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "again"}).status_code == 200


def test_a_signed_token_with_a_non_uuid_subject_is_rejected(client):
    import jwt

    from app.core.settings import get_settings

    forged = jwt.encode(
        {"sub": "not-a-uuid", "role": "ADMIN", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        get_settings().jwt_secret,
        algorithm="HS256",
    )
    client.cookies.set("access_token", forged)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_refresh_without_a_refresh_cookie_is_rejected(client):
    client.cookies.set("csrf_token", "pair")
    response = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "pair"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_REFRESH"


def test_a_write_with_the_header_but_no_cookie_is_refused(client):
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "pair"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_FAILED"


def test_a_role_cannot_be_chosen_at_registration(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "sneaky@example.com", "password": PASSWORD, "role": "ADMIN"},
    )
    assert response.status_code == 201
    assert response.json()["data"]["role"] == "VIEWER"


def test_login_hashes_even_when_the_email_is_unknown(monkeypatch, client):
    # Equal work either way: login timing must not reveal which addresses exist.
    calls = []
    original = auth_service.verify_password

    def spy(password, password_hash):
        calls.append(password_hash)
        return original(password, password_hash)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    register(client)
    client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "whatever"})
    assert len(calls) == 1


def test_logout_clears_every_cookie(client):
    register(client)
    login(client)
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    lines = response.headers.get_list("set-cookie")
    for name in ("access_token", "refresh_token", "csrf_token"):
        line = next(c for c in lines if c.startswith(f"{name}="))
        assert "Max-Age=0" in line or "expires=" in line.lower()
