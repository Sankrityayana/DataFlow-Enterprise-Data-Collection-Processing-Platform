import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import require_roles
from app.database.session import get_session_factory
from app.main import create_app
from app.models import User

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client():
    app = create_app()

    @app.get("/api/v1/admin-only")
    def admin_only(user: User = Depends(require_roles("ADMIN"))) -> dict:
        return {"success": True, "data": {"email": user.email}, "message": ""}

    return TestClient(app, raise_server_exceptions=False)


def register_and_login(client, email):
    client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


def promote(email, role):
    session = get_session_factory()()
    user = session.scalar(select(User).where(User.email == email))
    user.role = role
    session.commit()
    session.close()


def test_anonymous_caller_is_unauthenticated(client):
    assert client.get("/api/v1/admin-only").status_code == 401


def test_viewer_is_forbidden(client):
    register_and_login(client, "viewer@example.com")
    response = client.get("/api/v1/admin-only")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_admin_is_allowed(client):
    register_and_login(client, "admin@example.com")
    promote("admin@example.com", "ADMIN")
    client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": PASSWORD})
    assert client.get("/api/v1/admin-only").status_code == 200
