import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
    ]
}


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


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


def csrf(client):
    return client.cookies.get("csrf_token")


def make_dataset(client):
    return client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]


def add_schema(client, dataset_id, definition=None):
    return client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": definition or DEFINITION},
        headers={"X-CSRF-Token": csrf(client)},
    )


def test_a_schema_version_is_created_and_numbered(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_schema(client, dataset_id)
    assert response.status_code == 201
    assert response.json()["data"]["version"] == 1


def test_the_dataset_points_at_the_newest_version(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    add_schema(client, dataset_id)
    add_schema(client, dataset_id)
    assert (
        client.get(f"/api/v1/datasets/{dataset_id}").json()["data"]["current_schema_version"] == 2
    )


def test_version_one_is_unchanged_after_version_two(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    add_schema(client, dataset_id)
    first = client.get(f"/api/v1/datasets/{dataset_id}/schemas/1").json()["data"]["definition"]
    add_schema(client, dataset_id, {"fields": [{"name": "other", "type": "string"}]})
    again = client.get(f"/api/v1/datasets/{dataset_id}/schemas/1").json()["data"]["definition"]
    assert first == again


def test_an_unknown_field_type_is_rejected_with_the_field_named(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_schema(client, dataset_id, {"fields": [{"name": "a", "type": "blob"}]})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_SCHEMA"
    assert response.json()["error"]["field"] == "fields.0.type"


def test_a_schema_with_no_fields_is_rejected(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    assert add_schema(client, dataset_id, {"fields": []}).status_code == 422


def test_duplicate_field_names_are_rejected(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    definition = {"fields": [{"name": "a", "type": "string"}, {"name": "a", "type": "string"}]}
    assert add_schema(client, dataset_id, definition).status_code == 422


def test_an_unknown_version_is_a_404(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    assert client.get(f"/api/v1/datasets/{dataset_id}/schemas/9").status_code == 404


def test_versions_are_listed_in_order(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    add_schema(client, dataset_id)
    add_schema(client, dataset_id)
    versions = [
        row["version"]
        for row in client.get(f"/api/v1/datasets/{dataset_id}/schemas").json()["data"]["items"]
    ]
    assert versions == [1, 2]
