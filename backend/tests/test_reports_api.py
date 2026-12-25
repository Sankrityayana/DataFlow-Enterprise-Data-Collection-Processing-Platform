import pytest
from fastapi.testclient import TestClient

from app.database.session import get_session_factory
from app.main import create_app
from app.worker import process_all

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "status", "type": "string"},
    ]
}
CSV = (
    b"record_id,email,status\n"
    b"1,a@example.com,comp\n"
    b"2,b@example.com,COMPLETED\n"
    b"x,c@example.com,COMPLETED\n"
)


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def csrf(client):
    return client.cookies.get("csrf_token")


def run_worker():
    session = get_session_factory()()
    try:
        process_all(session)
    finally:
        session.close()


def sign_in(client, email="root@example.com", role="ADMIN"):
    client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    if role != "VIEWER":
        from sqlalchemy import select

        from app.models import User

        session = get_session_factory()()
        user = session.scalar(select(User).where(User.email == email))
        user.role = role
        session.commit()
        session.close()
    client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


def setup(client, content=CSV):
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
    client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={
            "rule_name": "map status",
            "field_name": "status",
            "operation": "value_map",
            "configuration": {"aliases": {"comp": "COMPLETED"}},
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", content, "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    run_worker()
    return dataset_id


def test_the_report_counts_every_classification(client):
    sign_in(client)
    dataset_id = setup(client)
    report = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]
    assert report["records"]["total"] == 3
    assert report["records"]["valid"] == 1
    assert report["records"]["corrected"] == 1
    assert report["records"]["quarantined"] == 1
    assert report["records"]["rejected"] == 0


def test_completeness_counts_required_fields_only(client):
    sign_in(client)
    dataset_id = setup(client)
    report = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]
    completeness = report["metrics"]["completeness"]
    # Two required fields over three records: every one is present in this file.
    assert completeness == {"numerator": 6, "denominator": 6, "percent": 100.0}


def test_initial_and_post_cleaning_validity_are_separate(client):
    sign_in(client)
    dataset_id = setup(client)
    metrics = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]["metrics"]
    # Initial: two of three records passed validation.
    assert metrics["validity_initial"]["numerator"] == 2
    assert metrics["validity_initial"]["denominator"] == 3
    # After cleaning: one valid plus one corrected.
    assert metrics["validity_post_cleaning"]["numerator"] == 2
    assert metrics["validity_post_cleaning"]["percent"] == 66.67


def test_the_correction_rate_is_the_corrected_share(client):
    sign_in(client)
    dataset_id = setup(client)
    metrics = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]["metrics"]
    assert metrics["correction_rate"] == {"numerator": 1, "denominator": 3, "percent": 33.33}


def test_the_duplicate_rate_is_zero_when_no_duplicates(client):
    sign_in(client)
    dataset_id = setup(client)
    metrics = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]["metrics"]
    assert metrics["duplicate_rate"] == {"numerator": 0, "denominator": 3, "percent": 0.0}


def test_a_zero_denominator_is_null_not_zero(client):
    sign_in(client)
    # A schema with no required fields: completeness has 0 as its denominator.
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "optional", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": {"fields": [{"name": "note", "type": "string"}]}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", b"note\nhello\n", "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    run_worker()

    report = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]
    assert report["metrics"]["completeness"] == {
        "numerator": 0,
        "denominator": 0,
        "percent": None,
    }


def test_a_dataset_with_no_completed_job_is_refused(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "empty", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    response = client.get(f"/api/v1/datasets/{dataset_id}/quality-report")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_INGESTION"


def test_a_stranger_cannot_read_the_report(client):
    sign_in(client)
    dataset_id = setup(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com", role="OPERATOR")
    assert client.get(f"/api/v1/datasets/{dataset_id}/quality-report").status_code == 404


def test_the_report_issues_match_the_issue_list(client):
    sign_in(client)
    dataset_id = setup(client)
    report = client.get(f"/api/v1/datasets/{dataset_id}/quality-report").json()["data"]
    job_id = report["job_id"]
    issues = client.get(f"/api/v1/ingestions/{job_id}/issues").json()["data"]
    assert report["issues"]["total"] == issues["total"]


def test_the_dashboard_counts_what_the_report_says(client):
    sign_in(client)
    setup(client)
    body = client.get("/api/v1/dashboard").json()["data"]
    assert body["overview"]["datasets"] == 1
    assert body["overview"]["jobs"] == 1
    assert body["overview"]["processed_records"] == 3
    assert body["overview"]["quarantined_records"] == 1
    assert body["overview"]["open_quarantine"] == 1
    assert body["quality"]["validity_post_cleaning"]["denominator"] == 3


def test_the_dashboard_lists_recent_jobs_with_a_duration(client):
    sign_in(client)
    setup(client)
    activity = client.get("/api/v1/dashboard").json()["data"]["activity"]
    job = activity["recent_jobs"][0]
    assert job["status"] == "COMPLETED_WITH_ERRORS"
    assert job["duration_seconds"] is not None
    assert activity["failure_rate"] == {"numerator": 0, "denominator": 1, "percent": 0.0}


def test_the_dashboard_is_empty_for_a_user_with_no_datasets(client):
    sign_in(client, "viewer@example.com", role="VIEWER")
    body = client.get("/api/v1/dashboard").json()["data"]
    assert body["overview"]["datasets"] == 0
    assert body["overview"]["processed_records"] == 0
    assert body["datasets"] == []


def test_the_dashboard_lists_each_dataset(client):
    sign_in(client)
    dataset_id = setup(client)
    listed = client.get("/api/v1/dashboard").json()["data"]["datasets"]
    assert listed[0]["id"] == dataset_id
    assert listed[0]["processed_records"] == 3
    assert listed[0]["quarantined_records"] == 1


def test_a_queued_job_has_no_duration_yet(client):
    sign_in(client)
    dataset_id = setup(client)
    # A second upload that no worker has touched: it is queued, so it has no timestamps.
    client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("g.csv", b"record_id,email\n7,g@example.com\n", "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    activity = client.get("/api/v1/dashboard").json()["data"]["activity"]
    queued = [job for job in activity["recent_jobs"] if job["status"] == "QUEUED"]
    assert queued and queued[0]["duration_seconds"] is None


def test_the_dashboard_hides_datasets_from_a_stranger(client):
    sign_in(client)
    setup(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    # An operator with no grant on the dataset: the dashboard must show them nothing.
    sign_in(client, "other@example.com", role="OPERATOR")
    body = client.get("/api/v1/dashboard").json()["data"]
    assert body["overview"]["datasets"] == 0
    assert body["overview"]["processed_records"] == 0
    assert body["datasets"] == []
