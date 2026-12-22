from fastapi.testclient import TestClient

from app.database.session import get_session
from app.main import create_app


class FailingSession:
    def execute(self, *args, **kwargs):
        raise RuntimeError("database down")


def test_health_reports_ok_when_the_database_answers():
    response = TestClient(create_app()).get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["success"] is True
    assert body["data"] == {"status": "ok", "database": "reachable"}


def test_health_reports_degraded_instead_of_raising():
    app = create_app()
    app.dependency_overrides[get_session] = lambda: FailingSession()
    response = TestClient(app, raise_server_exceptions=False).get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["data"] == {"status": "degraded", "database": "unreachable"}
