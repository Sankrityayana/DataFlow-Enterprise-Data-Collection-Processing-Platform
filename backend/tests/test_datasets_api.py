import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"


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


def create(client, name="sales", source_type="CSV"):
    return client.post(
        "/api/v1/datasets",
        json={"name": name, "description": "monthly sales", "source_type": source_type},
        headers={"X-CSRF-Token": csrf(client)},
    )


def test_creating_a_dataset_returns_it(client):
    sign_in(client, "op@example.com")
    response = create(client)
    assert response.status_code == 201
    body = response.json()
    assert body["data"]["name"] == "sales"
    assert body["data"]["status"] == "ACTIVE"
    assert body["data"]["current_schema_version"] == 0


def test_a_duplicate_name_is_refused(client):
    sign_in(client, "op@example.com")
    create(client)
    assert create(client).status_code == 409


def test_creating_without_the_csrf_header_is_refused(client):
    sign_in(client, "op@example.com")
    response = client.post("/api/v1/datasets", json={"name": "x", "source_type": "CSV"})
    assert response.status_code == 403


def test_an_unknown_source_type_is_rejected(client):
    sign_in(client, "op@example.com")
    assert create(client, source_type="XML").status_code == 422


def test_a_viewer_cannot_create_a_dataset(client):
    sign_in(client, "viewer@example.com", role="VIEWER")
    assert create(client).status_code == 403


def test_the_list_shows_only_datasets_you_can_see(client):
    sign_in(client, "first@example.com")
    create(client, name="mine")
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "second@example.com")
    body = client.get("/api/v1/datasets").json()["data"]
    assert body["total"] == 0


def test_an_admin_sees_every_dataset(client):
    sign_in(client, "first@example.com")
    create(client, name="theirs")
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")
    assert client.get("/api/v1/datasets").json()["data"]["total"] == 1


def test_a_stranger_gets_404_not_403(client):
    sign_in(client, "first@example.com")
    dataset_id = create(client).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "second@example.com")
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 404


def test_patch_renames_and_archive_sets_the_status(client):
    sign_in(client, "op@example.com")
    dataset_id = create(client).json()["data"]["id"]
    patched = client.patch(
        f"/api/v1/datasets/{dataset_id}",
        json={"name": "renamed"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert patched.json()["data"]["name"] == "renamed"
    archived = client.post(
        f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)}
    )
    assert archived.json()["data"]["status"] == "ARCHIVED"


def test_search_and_pagination(client):
    sign_in(client, "op@example.com")
    for name in ("alpha", "beta", "gamma"):
        create(client, name=name)
    assert client.get("/api/v1/datasets", params={"search": "bet"}).json()["data"]["total"] == 1
    page = client.get("/api/v1/datasets", params={"limit": 2, "offset": 0}).json()["data"]
    assert len(page["items"]) == 2
    assert page["total"] == 3


def test_a_granted_viewer_can_read_but_not_patch(client):
    sign_in(client, "op@example.com")
    dataset_id = create(client).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "reader@example.com", role="VIEWER")
    reader_id = client.get("/api/v1/auth/me").json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    # Permissions are an admin operation, so the owner cannot hand out access.
    sign_in(client, "root@example.com", role="ADMIN")
    granted = client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        json={"user_id": reader_id, "level": "VIEW"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert granted.status_code == 201
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "reader@example.com", role="VIEWER")
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 200
    listed = client.get("/api/v1/datasets").json()["data"]
    assert [row["id"] for row in listed["items"]] == [dataset_id]
    denied = client.patch(
        f"/api/v1/datasets/{dataset_id}",
        json={"name": "hijacked"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert denied.status_code == 404


def test_a_grant_can_be_revoked(client):
    sign_in(client, "op@example.com")
    dataset_id = create(client).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "reader@example.com", role="VIEWER")
    reader_id = client.get("/api/v1/auth/me").json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "root@example.com", role="ADMIN")
    client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        json={"user_id": reader_id, "level": "VIEW"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    revoked = client.delete(
        f"/api/v1/datasets/{dataset_id}/permissions/{reader_id}",
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert revoked.status_code == 200
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "reader@example.com", role="VIEWER")
    assert client.get(f"/api/v1/datasets/{dataset_id}").status_code == 404


def test_a_non_admin_cannot_grant_permissions(client):
    sign_in(client, "op@example.com")
    dataset_id = create(client).json()["data"]["id"]
    me = client.get("/api/v1/auth/me").json()["data"]["id"]
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        json={"user_id": me, "level": "MANAGE"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 403


def test_an_invalid_status_filter_is_rejected(client):
    sign_in(client, "op@example.com")
    assert client.get("/api/v1/datasets", params={"status": "GARBAGE"}).status_code == 422


def test_an_archived_dataset_refuses_a_new_schema_over_http(client):
    sign_in(client, "op@example.com")
    dataset_id = create(client).json()["data"]["id"]
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": {"fields": [{"name": "a", "type": "string"}]}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_ARCHIVED"
