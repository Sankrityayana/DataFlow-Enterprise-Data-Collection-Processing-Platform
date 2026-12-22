from fastapi import Response

from app.api.auth import _set_session_cookies
from app.core.settings import get_settings


def test_production_cookies_are_secure(monkeypatch):
    # Anything but tests must mark the cookies HTTPS-only, or a deploy leaks them in the clear.
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pw@host:5432/db")
    get_settings.cache_clear()

    response = Response()
    _set_session_cookies(response, "access", "refresh")
    lines = response.headers.getlist("set-cookie")
    assert len(lines) == 3
    assert all("Secure" in line for line in lines)
    assert all("SameSite=lax" in line for line in lines)


def test_development_cookies_are_not_secure_so_localhost_works():
    response = Response()
    _set_session_cookies(response, "access", "refresh")
    assert all("Secure" not in line for line in response.headers.getlist("set-cookie"))
