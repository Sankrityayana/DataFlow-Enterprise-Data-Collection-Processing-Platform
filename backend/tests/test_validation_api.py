import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.worker import process_all

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True, "unique": True},
        {"name": "email", "type": "email", "required": True},
    ]
}
BAD = b"record_id,email\n1,a@example.com\nx,nope\n"


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def run_worker():
    from app.database.session import get_session_factory

    session = get_session_factory()()
    try:
        process_all(session)
    finally:
        session.close()


def csrf(client):
    return client.cookies.get("csrf_token")


def sign_in(client, email="op@example.com", role="OPERATOR"):
    client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    if role != "VIEWER":
        from sqlalchemy import select

        from app.database.session import get_session_factory
        from app.models import User

        session = get_session_factory()()
        user = session.scalar(select(User).where(User.email == email))
        user.role = role
        session.commit()
        session.close()
    client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


def setup_job(client, content=BAD):
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": DEFINITION},
        headers={"X-CSRF-Token": csrf(client)},
    )
    job_id = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", content, "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    run_worker()
    return job_id


def test_uploading_a_bad_file_reports_the_job_as_completed_with_errors(client):
    sign_in(client)
    job_id = setup_job(client)
    job = client.get(f"/api/v1/ingestions/{job_id}").json()["data"]
    assert job["status"] == "COMPLETED_WITH_ERRORS"
    assert job["rejected_records"] == 1


def test_issues_can_be_listed(client):
    sign_in(client)
    job_id = setup_job(client)
    body = client.get(f"/api/v1/ingestions/{job_id}/issues").json()["data"]
    assert body["total"] >= 2
    codes = {row["error_code"] for row in body["items"]}
    assert "TYPE_MISMATCH" in codes


def test_issues_can_be_filtered_by_severity(client):
    sign_in(client)
    job_id = setup_job(client, b"record_id,email,extra\n1,a@example.com,x\n")
    errors = client.get(f"/api/v1/ingestions/{job_id}/issues", params={"severity": "ERROR"}).json()[
        "data"
    ]
    warnings = client.get(
        f"/api/v1/ingestions/{job_id}/issues", params={"severity": "WARNING"}
    ).json()["data"]
    assert errors["total"] == 0
    assert warnings["total"] == 1


def test_an_invalid_severity_filter_is_rejected(client):
    sign_in(client)
    job_id = setup_job(client)
    response = client.get(f"/api/v1/ingestions/{job_id}/issues", params={"severity": "NOPE"})
    assert response.status_code == 422


def test_the_report_matches_the_issues(client):
    sign_in(client)
    job_id = setup_job(client)
    report = client.get(f"/api/v1/ingestions/{job_id}/report").json()["data"]
    issues = client.get(f"/api/v1/ingestions/{job_id}/issues").json()["data"]
    assert report["issues"]["total"] == issues["total"]
    assert report["records"]["INVALID"] == report["rejected_records"]


def test_a_stranger_cannot_read_the_issues(client):
    sign_in(client)
    job_id = setup_job(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com")
    assert client.get(f"/api/v1/ingestions/{job_id}/issues").status_code == 404
    assert client.get(f"/api/v1/ingestions/{job_id}/report").status_code == 404


def test_an_unknown_job_report_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert client.get(f"/api/v1/ingestions/{uuid4()}/report").status_code == 404


def test_a_schema_rule_referencing_an_unknown_field_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "rules", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {
                "fields": [{"name": "a", "type": "string"}],
                "rules": [{"type": "date_order", "fields": ["a", "ghost"]}],
            }
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "rules.0.fields"


def test_an_unknown_rule_type_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "rules2", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {"fields": [{"name": "a", "type": "string"}], "rules": [{"type": "x"}]}
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422


def test_a_rules_block_that_is_not_a_list_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "r1", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {
                "fields": [{"name": "a", "type": "string"}],
                "rules": {"type": "date_order"},
            }
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "rules"


def test_a_rule_without_fields_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "r2", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {
                "fields": [{"name": "a", "type": "string"}],
                "rules": [{"type": "date_order"}],
            }
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "rules.0.fields"


def test_a_rule_target_that_is_not_declared_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "r3", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {
                "fields": [{"name": "a", "type": "decimal"}],
                "rules": [{"type": "sum_equals", "fields": ["a"], "target": "ghost"}],
            }
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "rules.0.target"


def test_an_unknown_comparison_operator_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "r4", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {
                "fields": [{"name": "a", "type": "decimal"}, {"name": "b", "type": "decimal"}],
                "rules": [{"type": "compare_fields", "fields": ["a", "b"], "operator": "sideways"}],
            }
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "rules.0.operator"


def test_a_field_name_longer_than_its_column_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "longnames", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": {"fields": [{"name": "f" * 250, "type": "string"}]}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "fields.0.name"
