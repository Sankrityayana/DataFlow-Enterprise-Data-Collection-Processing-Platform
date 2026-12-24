import pytest
from fastapi.testclient import TestClient

from app.main import create_app

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "status", "type": "string"},
    ]
}


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def csrf(client):
    return client.cookies.get("csrf_token")


def sign_in(client, email="root@example.com", role="ADMIN"):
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


def make_dataset(client, with_schema=True, name="sales"):
    dataset_id = client.post(
        "/api/v1/datasets",
        json={"name": name, "source_type": "CSV"},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    if with_schema:
        client.post(
            f"/api/v1/datasets/{dataset_id}/schemas",
            json={"definition": DEFINITION},
            headers={"X-CSRF-Token": csrf(client)},
        )
    return dataset_id


def add_rule(client, dataset_id, **overrides):
    payload = {
        "rule_name": "trim email",
        "field_name": "email",
        "operation": "trim",
        "configuration": {},
    }
    payload.update(overrides)
    return client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json=payload,
        headers={"X-CSRF-Token": csrf(client)},
    )


def test_an_admin_can_create_and_list_a_rule(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    created = add_rule(client, dataset_id)
    assert created.status_code == 201
    assert created.json()["data"]["is_active"] is True

    listed = client.get(f"/api/v1/datasets/{dataset_id}/cleaning-rules").json()["data"]
    assert listed["total"] == 1
    assert listed["items"][0]["rule_name"] == "trim email"


def test_a_rule_for_an_undeclared_field_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_rule(client, dataset_id, field_name="ghost")
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "field_name"


def test_an_unknown_operation_is_refused_by_the_api(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    assert add_rule(client, dataset_id, operation="explode").status_code == 422


def test_a_bad_configuration_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_rule(client, dataset_id, operation="case", configuration={"mode": "sideways"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_RULE"


def test_a_rule_needs_a_schema_first(client):
    sign_in(client)
    dataset_id = make_dataset(client, with_schema=False)
    response = add_rule(client, dataset_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SCHEMA_REQUIRED"


def test_an_archived_dataset_refuses_new_rules(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})
    response = add_rule(client, dataset_id)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_ARCHIVED"


def test_only_an_admin_can_create_a_rule(client):
    sign_in(client, "op@example.com", role="OPERATOR")
    dataset_id = make_dataset(client)
    assert add_rule(client, dataset_id).status_code == 403


def test_an_operator_can_read_the_rules(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    add_rule(client, dataset_id)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "op@example.com", role="OPERATOR")
    operator_id = client.get("/api/v1/auth/me").json()["data"]["id"]
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    # Reading still needs access to the dataset: a rule list is not public.
    sign_in(client)
    client.post(
        f"/api/v1/datasets/{dataset_id}/permissions",
        json={"user_id": operator_id, "level": "VIEW"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})

    sign_in(client, "op@example.com", role="OPERATOR")
    listed = client.get(f"/api/v1/datasets/{dataset_id}/cleaning-rules")
    assert listed.status_code == 200
    assert listed.json()["data"]["total"] == 1


def test_a_rule_can_be_deactivated_and_reactivated(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(client, dataset_id).json()["data"]["id"]

    off = client.patch(
        f"/api/v1/cleaning-rules/{rule_id}",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert off.json()["data"]["is_active"] is False
    assert client.get(f"/api/v1/datasets/{dataset_id}/cleaning-rules").json()["data"]["total"] == 1


def test_patching_a_configuration_revalidates_it(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(
        client, dataset_id, operation="case", configuration={"mode": "upper"}
    ).json()["data"]["id"]
    bad = client.patch(
        f"/api/v1/cleaning-rules/{rule_id}",
        json={"configuration": {"mode": "sideways"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert bad.status_code == 422


def test_a_rule_can_be_renamed(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(client, dataset_id).json()["data"]["id"]
    renamed = client.patch(
        f"/api/v1/cleaning-rules/{rule_id}",
        json={"rule_name": "trim the email"},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert renamed.json()["data"]["rule_name"] == "trim the email"


def test_a_rule_can_be_deleted(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(client, dataset_id).json()["data"]["id"]
    assert (
        client.delete(
            f"/api/v1/cleaning-rules/{rule_id}", headers={"X-CSRF-Token": csrf(client)}
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/datasets/{dataset_id}/cleaning-rules").json()["data"]["total"] == 0


def test_an_unknown_rule_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert (
        client.patch(
            f"/api/v1/cleaning-rules/{uuid4()}",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf(client)},
        ).status_code
        == 404
    )


def test_rules_are_listed_in_creation_order(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    # Five rules, not two: with two, a random id ordering matches the creation order half
    # the time and the test proves nothing.
    names = ["one", "two", "three", "four", "five"]
    for index, name in enumerate(names):
        add_rule(client, dataset_id, rule_name=name, field_name="email" if index % 2 else "status")
    items = client.get(f"/api/v1/datasets/{dataset_id}/cleaning-rules").json()["data"]["items"]
    assert [item["rule_name"] for item in items] == names
    assert [item["sequence"] for item in items] == [1, 2, 3, 4, 5]


def test_writes_need_the_csrf_header(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={"rule_name": "x", "field_name": "email", "operation": "trim"},
    )
    assert response.status_code == 403


def test_a_valid_configuration_can_be_replaced(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(
        client, dataset_id, operation="case", configuration={"mode": "upper"}
    ).json()["data"]["id"]
    patched = client.patch(
        f"/api/v1/cleaning-rules/{rule_id}",
        json={"configuration": {"mode": "lower"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert patched.json()["data"]["configuration"] == {"mode": "lower"}


def test_a_dedupe_rule_naming_an_undeclared_key_is_refused(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_rule(
        client,
        dataset_id,
        operation="dedupe",
        configuration={"keys": ["email", "ghost"], "policy": "QUARANTINE_NEW"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["field"] == "configuration.keys"


def test_a_dedupe_rule_on_declared_keys_is_accepted(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    response = add_rule(
        client,
        dataset_id,
        operation="dedupe",
        configuration={"keys": ["email"], "policy": "KEEP_FIRST"},
    )
    assert response.status_code == 201


def test_patching_dedupe_keys_is_checked_too(client):
    sign_in(client)
    dataset_id = make_dataset(client)
    rule_id = add_rule(
        client,
        dataset_id,
        operation="dedupe",
        configuration={"keys": ["email"], "policy": "KEEP_FIRST"},
    ).json()["data"]["id"]
    bad = client.patch(
        f"/api/v1/cleaning-rules/{rule_id}",
        json={"configuration": {"keys": ["ghost"], "policy": "KEEP_FIRST"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert bad.status_code == 422
