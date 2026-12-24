import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.worker import process_all

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "amount", "type": "decimal"},
    ]
}
CSV = (
    b"record_id,email,amount\n"
    b"1,a@example.com,10.00\n"
    b"2,b@example.com,20.00\n"
    b"2,b@example.com,20.00\n"
    b"x,nope,\n"
)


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


def make_dataset(client, with_data=True, name="sales"):
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": name, "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": DEFINITION},
        headers={"X-CSRF-Token": csrf(client)},
    )
    if with_data:
        client.post(
            f"/api/v1/datasets/{dataset_id}/ingestions/upload",
            files={"file": ("f.csv", CSV, "text/csv")},
            headers={"X-CSRF-Token": csrf(client)},
        )
        run_worker()
    return dataset_id


def test_the_profile_reports_the_batch(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    body = client.get(f"/api/v1/datasets/{dataset_id}/profile").json()["data"]
    assert body["total_records"] == 4
    assert body["schema_version"] == 1
    assert body["duplicate_records"] == 1
    assert body["invalid_records"] == 1
    names = [field["name"] for field in body["fields"]]
    assert names == ["record_id", "email", "amount"]


def test_the_profile_reconciles_with_validation(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    body = client.get(f"/api/v1/datasets/{dataset_id}/profile").json()["data"]
    assert body["complete_records"] + body["records_with_missing"] == body["total_records"]


def test_profiling_a_dataset_with_no_ingestion_is_a_409(client):
    sign_in(client)
    dataset_id = make_dataset(client, with_data=False)
    response = client.get(f"/api/v1/datasets/{dataset_id}/profile")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NO_INGESTION"


def test_records_can_be_listed_and_filtered(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    body = client.get(f"/api/v1/datasets/{dataset_id}/records").json()["data"]
    assert body["total"] == 4

    invalid = client.get(
        f"/api/v1/datasets/{dataset_id}/records", params={"status": "INVALID"}
    ).json()["data"]
    assert invalid["total"] == 1
    assert invalid["items"][0]["validation_status"] == "INVALID"


def test_a_record_detail_returns_its_payload(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    listed = client.get(f"/api/v1/datasets/{dataset_id}/records").json()["data"]["items"]
    record_id = listed[0]["id"]
    body = client.get(f"/api/v1/datasets/{dataset_id}/records/{record_id}").json()["data"]
    assert body["id"] == record_id
    assert "email" in body["payload"]


def test_a_record_from_another_dataset_is_a_404(client):
    sign_in(client)
    first = make_dataset(client)
    second = make_dataset(client, name="sales-two")
    record_id = client.get(f"/api/v1/datasets/{first}/records").json()["data"]["items"][0]["id"]
    assert client.get(f"/api/v1/datasets/{second}/records/{record_id}").status_code == 404


def test_a_stranger_cannot_read_the_profile_or_records(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com")
    assert client.get(f"/api/v1/datasets/{dataset_id}/profile").status_code == 404
    assert client.get(f"/api/v1/datasets/{dataset_id}/records").status_code == 404


def test_an_invalid_status_filter_is_rejected(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = client.get(f"/api/v1/datasets/{dataset_id}/records", params={"status": "NOPE"})
    assert response.status_code == 422


def test_an_unknown_record_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    dataset_id = make_dataset(client)
    assert client.get(f"/api/v1/datasets/{dataset_id}/records/{uuid4()}").status_code == 404


def test_records_can_be_narrowed_to_one_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    # A second upload: the list spans both jobs unless it is told which one to read.
    client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("g.csv", b"record_id,email,amount\n9,z@example.com,1.00\n", "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    run_worker()
    everything = client.get(f"/api/v1/datasets/{dataset_id}/records").json()["data"]
    assert everything["total"] == 5

    profile = client.get(f"/api/v1/datasets/{dataset_id}/profile").json()["data"]
    narrowed = client.get(
        f"/api/v1/datasets/{dataset_id}/records", params={"job_id": profile["job_id"]}
    ).json()["data"]
    assert narrowed["total"] == 1
    assert all(row["job_id"] == profile["job_id"] for row in narrowed["items"])


def test_every_record_reports_its_job(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    items = client.get(f"/api/v1/datasets/{dataset_id}/records").json()["data"]["items"]
    assert all(row["job_id"] for row in items)
