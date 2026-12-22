import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client():
    app = create_app()

    @app.get("/boom")
    def boom():
        raise RuntimeError("kaboom")

    @app.get("/typed")
    def typed(count: int):
        return {"count": count}

    return TestClient(app, raise_server_exceptions=False)


def test_validation_failure_uses_the_envelope(client):
    response = client.get("/typed", params={"count": "abc"})
    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["field"] == "count"


def test_unknown_route_uses_the_envelope(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "HTTP_ERROR"


def test_unhandled_error_leaks_nothing(client):
    response = client.get("/boom")
    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    text = response.text
    assert "Traceback" not in text
    assert "kaboom" not in text
    assert "/scratch" not in text
