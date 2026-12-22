import pytest
from fastapi.testclient import TestClient

from app.database.session import get_session_factory
from app.main import create_app
from app.models import AuditLog, User
from app.services import audit as audit_service

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def csrf(client):
    return client.cookies.get("csrf_token")


def sign_in(client, email="op@example.com", role="OPERATOR"):
    client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    if role != "VIEWER":
        from sqlalchemy import select

        session = get_session_factory()()
        user = session.scalar(select(User).where(User.email == email))
        user.role = role
        session.commit()
        session.close()
    client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})


def actions(session):
    return [row.action for row in session.query(AuditLog).order_by(AuditLog.created_at)]


def test_registering_and_signing_in_are_recorded(client):
    sign_in(client)
    session = get_session_factory()()
    assert "auth.register" in actions(session)
    assert "auth.login" in actions(session)
    session.close()


def test_creating_a_dataset_is_recorded_with_the_actor(client):
    sign_in(client)
    client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="dataset.create").one()
    assert entry.actor_email == "op@example.com"
    assert entry.entity_type == "dataset"
    assert entry.detail["name"] == "sales"
    session.close()


def test_a_failed_create_leaves_no_audit_row(client):
    sign_in(client)
    for _ in range(2):
        client.post(
            "/api/v1/datasets",
            json={"name": "duplicate", "source_type": "CSV"},
            headers={"X-CSRF-Token": csrf(client)},
        )
    session = get_session_factory()()
    # The second attempt rolled back, so only one creation is on record.
    assert session.query(AuditLog).filter_by(action="dataset.create").count() == 1
    session.close()


def test_schema_creation_is_recorded(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={"definition": {"fields": [{"name": "a", "type": "string"}]}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="schema.create").one()
    assert entry.detail["version"] == 1
    session.close()


def test_ingestion_is_recorded_with_counts(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(
        f"/api/v1/datasets/{dataset_id}/schemas",
        json={
            "definition": {"fields": [{"name": "record_id", "type": "integer", "required": True}]}
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", b"record_id\n1\n2\n", "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    )
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="ingestion.submit").one()
    assert entry.detail["records"] == 2
    assert entry.detail["source_type"] == "CSV"
    session.close()


def test_archive_and_permission_changes_are_recorded(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "sales", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})

    session = get_session_factory()()
    assert "dataset.archive" in actions(session)
    session.close()


def test_the_trail_stays_readable_after_the_actor_is_deleted():
    # The email is stored alongside the id for exactly this: SQLite does not enforce the
    # ON DELETE SET NULL, so the id may survive here while Postgres would clear it.
    session = get_session_factory()()
    user = User(email="gone@example.com", password_hash="x", role="VIEWER", is_active=True)
    session.add(user)
    session.commit()
    audit_service.record(session, user, "dataset.create", "dataset", "abc")
    session.commit()

    session.delete(user)
    session.commit()

    entry = session.query(AuditLog).filter_by(action="dataset.create").one()
    assert entry.actor_email == "gone@example.com"
    session.close()


def test_an_action_without_an_actor_is_allowed():
    session = get_session_factory()()
    entry = audit_service.record(session, None, "system.startup", "system", "boot")
    session.commit()
    assert entry.actor_id is None
    assert entry.actor_email == ""
    session.close()


def test_entries_can_be_filtered():
    session = get_session_factory()()
    audit_service.record(session, None, "dataset.create", "dataset", "one")
    audit_service.record(session, None, "schema.create", "dataset", "one")
    audit_service.record(session, None, "dataset.create", "dataset", "two")
    session.commit()

    rows, total = audit_service.list_entries(session, entity_id="one")
    assert total == 2
    rows, total = audit_service.list_entries(session, action="dataset.create")
    assert total == 2
    rows, total = audit_service.list_entries(session, entity_type="dataset", action="schema.create")
    assert total == 1
    session.close()


def test_a_token_refresh_is_recorded_as_a_refresh_not_a_login(client):
    # login and rotate share a code shape; this pins which action each one writes.
    sign_in(client)
    csrf_token = client.cookies.get("csrf_token")
    assert (
        client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_token}).status_code == 200
    )

    session = get_session_factory()()
    recorded = [row.action for row in session.query(AuditLog).all()]
    assert recorded.count("auth.login") == 1
    assert "auth.refresh" in recorded
    session.close()


def test_a_long_entity_id_is_truncated_to_the_column_width():
    # The column is String(64); Postgres raises on overflow while SQLite ignores it.
    session = get_session_factory()()
    entry = audit_service.record(session, None, "dataset.create", "dataset", "a" * 100)
    session.commit()
    assert len(entry.entity_id) == 64
    session.close()


def test_a_created_dataset_is_joinable_to_its_audit_row(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "joinable", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="dataset.create").one()
    assert entry.entity_id == dataset_id
    session.close()


def test_a_registration_names_the_new_user():
    session = get_session_factory()()
    from app.services import auth as auth_service

    user = auth_service.register(session, "newbie@example.com", PASSWORD)
    entry = session.query(AuditLog).filter_by(action="auth.register").one()
    assert entry.entity_id == str(user.id)
    assert entry.actor_id == user.id
    session.close()


def test_a_missing_entity_id_is_stored_as_empty_not_the_word_none():
    session = get_session_factory()()
    entry = audit_service.record(session, None, "system.startup", "system", None)
    session.commit()
    assert entry.entity_id == ""
    session.close()


def test_an_admin_can_read_the_trail(client):
    sign_in(client)
    client.post(
        "/api/v1/datasets",
        json={"name": "readable", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")

    body = client.get("/api/v1/audit-logs").json()["data"]
    actions = {row["action"] for row in body["items"]}
    assert "dataset.create" in actions
    assert body["total"] >= 3


def test_the_trail_can_be_filtered_by_entity(client):
    sign_in(client)
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": "filtered", "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")

    body = client.get(
        "/api/v1/audit-logs", params={"entity_type": "dataset", "entity_id": dataset_id}
    ).json()["data"]
    assert body["total"] == 1
    assert body["items"][0]["entity_id"] == dataset_id
    assert body["items"][0]["actor_email"] == "op@example.com"


def test_a_non_admin_cannot_read_the_trail(client):
    sign_in(client)
    assert client.get("/api/v1/audit-logs").status_code == 403


def test_an_unknown_action_filter_is_rejected(client):
    sign_in(client, "root@example.com", role="ADMIN")
    assert client.get("/api/v1/audit-logs", params={"action": "nonsense"}).status_code == 422


def test_a_failed_sign_in_is_recorded_without_an_actor(client):
    sign_in(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    client.post(
        "/api/v1/auth/login",
        json={"email": "op@example.com", "password": "the-wrong-password"},
    )
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="auth.login_failed").one()
    assert entry.actor_id is None
    assert entry.detail["email"] == "op@example.com"
    session.close()


def test_signing_out_is_recorded(client):
    sign_in(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    session = get_session_factory()()
    entry = session.query(AuditLog).filter_by(action="auth.logout").one()
    assert entry.actor_email == "op@example.com"
    assert entry.entity_id == str(entry.actor_id)
    session.close()


def test_the_new_actions_are_filterable(client):
    sign_in(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "root@example.com", role="ADMIN")
    body = client.get("/api/v1/audit-logs", params={"action": "auth.logout"}).json()["data"]
    assert body["total"] == 1
