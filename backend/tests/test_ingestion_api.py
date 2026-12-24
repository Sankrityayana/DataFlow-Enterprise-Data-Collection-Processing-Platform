import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"
CSV = b"record_id,email\n1,a@example.com\n2,b@example.com\n"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
    ]
}


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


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


def make_dataset(client, with_schema=True):
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    if with_schema:
        client.post(
            f"/api/v1/datasets/{dataset_id}/schemas",
            json={"definition": DEFINITION},
            headers={"X-CSRF-Token": csrf(client)},
        )
    return dataset_id


def upload(client, dataset_id, content=CSV, filename="upload.csv", key=None):
    headers = {"X-CSRF-Token": csrf(client)}
    if key:
        headers["X-Idempotency-Key"] = key
    return client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": (filename, content, "text/csv")},
        headers=headers,
    )


def test_uploading_a_csv_queues_a_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = upload(client, dataset_id)
    assert response.status_code == 201
    body = response.json()["data"]
    # Queued, not done: the worker does the work, and a job that reads as finished
    # before anyone has looked at it would be a lie.
    assert body["status"] == "QUEUED"
    assert body["total_records"] == 2
    assert body["source_reference"] == "upload.csv"
    assert body["processed_records"] == 0


def test_upload_without_a_schema_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client, with_schema=False)
    response = upload(client, dataset_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCHEMA_REQUIRED"


def test_upload_without_the_csrf_header_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("upload.csv", CSV, "text/csv")},
    )
    assert response.status_code == 403


def test_a_stranger_cannot_upload_to_someone_elses_dataset(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com")
    assert upload(client, dataset_id).status_code == 404


def test_replaying_the_idempotency_key_returns_the_same_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    first = upload(client, dataset_id, key="same-key").json()["data"]["id"]
    again = upload(client, dataset_id, key="same-key")
    assert again.status_code == 201
    assert again.json()["data"]["id"] == first
    assert again.json()["message"] == "already ingested"


def test_a_missing_column_is_reported_with_its_name(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = upload(client, dataset_id, content=b"record_id\n1\n")
    assert response.status_code == 422
    assert "email" in response.json()["error"]["message"]


def test_jobs_can_be_listed_and_fetched(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    job_id = upload(client, dataset_id).json()["data"]["id"]
    listed = client.get("/api/v1/ingestions").json()["data"]
    assert listed["total"] == 1
    detail = client.get(f"/api/v1/ingestions/{job_id}").json()["data"]
    assert detail["id"] == job_id


def test_an_unknown_job_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert client.get(f"/api/v1/ingestions/{uuid4()}").status_code == 404


def test_a_stranger_cannot_read_a_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    job_id = upload(client, dataset_id).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com")
    assert client.get(f"/api/v1/ingestions/{job_id}").status_code == 404


def test_an_admin_sees_every_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    upload(client, dataset_id)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")
    assert client.get("/api/v1/ingestions").json()["data"]["total"] == 1


def test_jobs_can_be_filtered_by_dataset(client):
    sign_in(client)
    first = make_dataset(client)
    upload(client, first)
    second = client.post(
        "/api/v1/datasets",
        json={"name": "other", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]

    filtered = client.get("/api/v1/ingestions", params={"dataset_id": first}).json()["data"]
    assert filtered["total"] == 1
    assert filtered["items"][0]["dataset_id"] == first

    empty = client.get("/api/v1/ingestions", params={"dataset_id": second}).json()["data"]
    assert empty["total"] == 0


def test_filtering_by_a_dataset_you_cannot_see_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert client.get("/api/v1/ingestions", params={"dataset_id": uuid4()}).status_code == 404


def test_a_user_with_no_datasets_sees_no_jobs(client):
    # The owner uploads first, so a job exists that the newcomer must not see.
    sign_in(client)
    dataset_id = make_dataset(client)
    upload(client, dataset_id)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "newcomer@example.com", role="VIEWER")
    listed = client.get("/api/v1/ingestions").json()["data"]
    assert listed["total"] == 0
    assert listed["items"] == []


def test_a_json_upload_is_accepted(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    body = b'[{"record_id": 1, "email": "a@example.com"}]'
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("upload.json", body, "application/json")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 201
    assert response.json()["data"]["source_type"] == "JSON"


def test_an_xlsx_upload_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("upload.xlsx", b"PK\x03\x04", "application/vnd.ms-excel")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE"


def test_records_can_be_submitted_over_the_api(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/records",
        json={
            "source": "external_application",
            "records": [{"record_id": 4, "email": "d@example.com"}],
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 201
    body = response.json()["data"]
    assert body["source_type"] == "API"
    assert body["total_records"] == 1


def test_api_records_replay_on_the_idempotency_key(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    payload = {"source": "app", "records": [{"record_id": 1, "email": "a@example.com"}]}
    first = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/records",
        json=payload,
        headers={"X-CSRF-Token": csrf(client), "X-Idempotency-Key": "rest-1"},
    ).json()["data"]["id"]
    again = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/records",
        json=payload,
        headers={"X-CSRF-Token": csrf(client), "X-Idempotency-Key": "rest-1"},
    )
    assert again.json()["data"]["id"] == first
    assert again.json()["message"] == "already ingested"


def test_records_over_the_cap_are_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    records = [{"record_id": i, "email": "a@example.com"} for i in range(1001)]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/records",
        json={"source": "app", "records": records},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "TOO_MANY_RECORDS"


def grant_view(client, dataset_id, email, role="VIEWER"):
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, email, role=role)
    user_id = client.get("/api/v1/auth/me").json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")
    client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        json={"user_id": user_id, "level": "VIEW"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, email, role=role)


def test_a_view_only_user_cannot_upload(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    grant_view(client, dataset_id, "viewer@example.com")
    assert upload(client, dataset_id).status_code == 404


def test_a_view_only_user_cannot_submit_records(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    grant_view(client, dataset_id, "viewer@example.com")
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/records",
        json={"source": "app", "records": [{"record_id": 1, "email": "a@example.com"}]},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 404
