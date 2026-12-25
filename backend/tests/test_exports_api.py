import json

import pytest
from fastapi.testclient import TestClient

from app.database.session import get_session_factory
from app.main import create_app
from app.models import Export
from app.worker import process_all

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
    ]
}
GOOD = b"record_id,email\n1,a@example.com\n2,b@example.com\n"
BAD = b"record_id,email\n1,a@example.com\nx,not-an-email\n"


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


def setup(client, content=GOOD):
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
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", content, "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    run_worker()
    return dataset_id


def make_export(client, dataset_id, fmt="CSV", classification=""):
    return client.post(
        f"/api/v1/datasets/{dataset_id}/exports",
        json={"format": fmt, "classification": classification},
        headers={"X-CSRF-Token": csrf(client)},
    )


def test_a_csv_export_has_a_header_and_every_record(client):
    sign_in(client)
    dataset_id = setup(client)
    response = make_export(client, dataset_id)
    assert response.status_code == 201
    export_id = response.json()["data"]["id"]

    download = client.get(f"/api/v1/exports/{export_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    lines = download.text.splitlines()
    assert lines[0] == "record_id,email"
    assert len(lines) == 3


def test_a_json_export_carries_metadata(client):
    sign_in(client)
    dataset_id = setup(client)
    export_id = make_export(client, dataset_id, fmt="JSON").json()["data"]["id"]

    body = json.loads(client.get(f"/api/v1/exports/{export_id}/download").content)
    assert body["metadata"]["dataset_name"] == "sales"
    assert body["metadata"]["schema_version"] == 1
    assert len(body["records"]) == 2


def test_the_classification_filter_narrows_the_export(client):
    sign_in(client)
    dataset_id = setup(client, BAD)
    export_id = make_export(client, dataset_id, classification="QUARANTINED").json()["data"]["id"]
    lines = client.get(f"/api/v1/exports/{export_id}/download").text.splitlines()
    assert len(lines) == 2
    assert "not-an-email" in lines[1]


def test_the_export_row_records_the_metadata(client):
    sign_in(client)
    dataset_id = setup(client)
    export_id = make_export(client, dataset_id).json()["data"]["id"]
    detail = client.get(f"/api/v1/exports/{export_id}").json()["data"]
    assert detail["format"] == "CSV"
    assert detail["status"] == "COMPLETED"
    assert detail["schema_version"] == 1
    assert detail["requested_by"]

    session = get_session_factory()()
    row = session.query(Export).one()
    assert row.storage_reference.startswith(f"datasets/{dataset_id}/exports/")
    session.close()


def test_download_reports_the_right_content_type_for_json(client):
    sign_in(client)
    dataset_id = setup(client)
    export_id = make_export(client, dataset_id, fmt="JSON").json()["data"]["id"]
    response = client.get(f"/api/v1/exports/{export_id}/download")
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]


def test_a_stranger_cannot_see_or_download_the_export(client):
    sign_in(client)
    dataset_id = setup(client)
    export_id = make_export(client, dataset_id).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com", role="OPERATOR")
    assert client.get(f"/api/v1/exports/{export_id}").status_code == 404
    assert client.get(f"/api/v1/exports/{export_id}/download").status_code == 404
    assert client.get("/api/v1/exports").json()["data"]["total"] == 0


def test_a_viewer_cannot_create_an_export(client):
    sign_in(client)
    dataset_id = setup(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "viewer@example.com", role="VIEWER")
    response = make_export(client, dataset_id)
    assert response.status_code == 403


def test_an_archived_dataset_can_still_be_exported(client):
    sign_in(client)
    dataset_id = setup(client)
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})
    assert make_export(client, dataset_id).status_code == 201


def test_an_empty_dataset_is_refused_with_a_reason(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "empty", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": DEFINITION},
        headers={"X-CSRF-Token": csrf(client)},
    )
    response = make_export(client, dataset_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NOTHING_TO_EXPORT"


def test_an_unknown_export_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert client.get(f"/api/v1/exports/{uuid4()}").status_code == 404


def test_the_list_can_be_filtered_by_dataset(client):
    sign_in(client)
    dataset_id = setup(client)
    make_export(client, dataset_id)
    listed = client.get("/api/v1/exports", params={"dataset_id": dataset_id}).json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["dataset_id"] == dataset_id


def test_an_export_whose_file_is_gone_reports_a_404(client):
    sign_in(client)
    dataset_id = setup(client)
    export_id = make_export(client, dataset_id).json()["data"]["id"]

    session = get_session_factory()()
    row = session.query(Export).one()
    row.storage_reference = "datasets/missing/file.csv"
    session.commit()
    session.close()

    response = client.get(f"/api/v1/exports/{export_id}/download")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "EXPORT_FILE_MISSING"


def test_an_export_needs_the_csrf_header(client):
    sign_in(client)
    dataset_id = setup(client)
    assert (
        client.post(f"/api/v1/datasets/{dataset_id}/exports", json={"format": "CSV"}).status_code
        == 403
    )
