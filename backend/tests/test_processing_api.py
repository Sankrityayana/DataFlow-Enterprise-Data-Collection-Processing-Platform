import pytest
from fastapi.testclient import TestClient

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
CSV = b"record_id,email,status\n1, a@example.com ,comp\n2,b@example.com,COMP\n"


@pytest.fixture
def client():
    return TestClient(create_app(), raise_server_exceptions=False)


def csrf(client):
    return client.cookies.get("csrf_token")


def run_worker():
    from app.database.session import get_session_factory

    session = get_session_factory()()
    try:
        process_all(session)
    finally:
        session.close()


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


def setup_job(client, with_rule=True):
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
    if with_rule:
        client.post(
            f"/api/v1/datasets/{dataset_id}/cleaning-rules",
            json={
                "rule_name": "trim email",
                "field_name": "email",
                "operation": "trim",
                "configuration": {},
            },
            headers={"X-CSRF-Token": csrf(client)},
        )
    job_id = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("f.csv", CSV, "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    return dataset_id, job_id


def process(client, job_id):
    """Queues the job and lets the worker run it, which is what the API does not do."""
    response = client.post(
        f"/api/v1/ingestions/{job_id}/process", headers={"X-CSRF-Token": csrf(client)}
    )
    run_worker()
    return response


def test_queuing_a_job_returns_accepted_not_done(client):
    sign_in(client)
    _, job_id = setup_job(client)
    response = process(client, job_id)
    assert response.status_code == 202
    assert response.json()["data"]["status"] == "QUEUED"


def test_the_worker_classifies_the_records(client):
    sign_in(client)
    _, job_id = setup_job(client)
    process(client, job_id)

    report = client.get(f"/api/v1/ingestions/{job_id}/report").json()["data"]
    assert report["processing"]["by_classification"] == {"CORRECTED": 1, "VALID": 1}
    assert report["processing"]["transformations"] == 1


def test_a_job_without_rules_is_all_valid(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client, with_rule=False)
    process(client, job_id)
    body = client.get(f"/api/v1/datasets/{dataset_id}/processed-records").json()["data"]
    assert body["total"] == 2
    assert all(row["classification"] == "VALID" for row in body["items"])


def test_processing_needs_the_csrf_header(client):
    sign_in(client)
    _, job_id = setup_job(client)
    assert client.post(f"/api/v1/ingestions/{job_id}/process").status_code == 403


def test_a_stranger_cannot_process_a_job(client):
    sign_in(client)
    _, job_id = setup_job(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    # An operator, not an admin: an admin can process anything by design.
    sign_in(client, "other@example.com", role="OPERATOR")
    assert (
        client.post(
            f"/api/v1/ingestions/{job_id}/process", headers={"X-CSRF-Token": csrf(client)}
        ).status_code
        == 404
    )


def test_an_unknown_job_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert (
        client.post(
            f"/api/v1/ingestions/{uuid4()}/process", headers={"X-CSRF-Token": csrf(client)}
        ).status_code
        == 404
    )


def test_requeueing_a_finished_job_replaces_its_results(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client)
    process(client, job_id)
    first = client.get(f"/api/v1/datasets/{dataset_id}/processed-records").json()["data"]

    # The job must go back to QUEUED, or the worker would find nothing to do.
    requeued = client.post(
        f"/api/v1/ingestions/{job_id}/process", headers={"X-CSRF-Token": csrf(client)}
    )
    assert requeued.json()["data"]["status"] == "QUEUED"
    run_worker()

    second = client.get(f"/api/v1/datasets/{dataset_id}/processed-records").json()["data"]
    assert first["total"] == second["total"] == 2


def test_progress_reports_the_job_state(client):
    sign_in(client)
    _, job_id = setup_job(client)
    before = client.get(f"/api/v1/ingestions/{job_id}/progress").json()["data"]
    assert before["status"] == "QUEUED"
    assert before["percent"] == 0.0

    process(client, job_id)
    after = client.get(f"/api/v1/ingestions/{job_id}/progress").json()["data"]
    assert after["status"] == "COMPLETED"
    assert after["processed_records"] == 2
    assert after["percent"] == 100.0


def test_a_stranger_cannot_read_progress(client):
    sign_in(client)
    _, job_id = setup_job(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com", role="OPERATOR")
    assert client.get(f"/api/v1/ingestions/{job_id}/progress").status_code == 404


def test_processed_records_can_be_read_and_filtered(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client)
    process(client, job_id)

    everything = client.get(f"/api/v1/datasets/{dataset_id}/processed-records").json()["data"]
    assert everything["total"] == 2

    corrected = client.get(
        f"/api/v1/datasets/{dataset_id}/processed-records", params={"classification": "CORRECTED"}
    ).json()["data"]
    assert corrected["total"] == 1
    assert corrected["items"][0]["processed_payload"]["email"] == "a@example.com"


def test_the_transformation_log_shows_what_changed(client):
    sign_in(client)
    _, job_id = setup_job(client)
    process(client, job_id)

    body = client.get(f"/api/v1/ingestions/{job_id}/transformations").json()["data"]
    assert body["total"] == 1
    change = body["items"][0]
    assert change["field_name"] == "email"
    assert change["original_value"] == " a@example.com "
    assert change["corrected_value"] == "a@example.com"
    assert change["rule_id"]


def test_a_stranger_cannot_read_processed_records(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client)
    process(client, job_id)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com", role="OPERATOR")
    assert client.get(f"/api/v1/datasets/{dataset_id}/processed-records").status_code == 404
    assert client.get(f"/api/v1/ingestions/{job_id}/transformations").status_code == 404


def test_an_invalid_classification_filter_is_rejected(client):
    sign_in(client)
    dataset_id, _ = setup_job(client)
    response = client.get(
        f"/api/v1/datasets/{dataset_id}/processed-records", params={"classification": "NOPE"}
    )
    assert response.status_code == 422


def test_an_archived_dataset_refuses_processing(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client)
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})
    response = client.post(
        f"/api/v1/ingestions/{job_id}/process", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DATASET_ARCHIVED"


def test_a_rejected_duplicate_carries_its_reason(client):
    sign_in(client)
    dataset_id, _ = setup_job(client)
    client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={
            "rule_name": "dedupe email",
            "field_name": "email",
            "operation": "dedupe",
            "configuration": {"keys": ["email"], "policy": "REJECT_NEW"},
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    job_id = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={
            "file": (
                "d.csv",
                b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
                "text/csv",
            )
        },
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    process(client, job_id)

    rejected = client.get(
        f"/api/v1/datasets/{dataset_id}/processed-records", params={"classification": "REJECTED"}
    ).json()["data"]
    assert rejected["total"] == 1
    assert "email" in rejected["items"][0]["reason"]


def test_processed_records_can_be_narrowed_to_one_job(client):
    sign_in(client)
    dataset_id, job_id = setup_job(client)
    process(client, job_id)

    second_job = client.post(
        f"/api/v1/datasets/{dataset_id}/ingestions/upload",
        files={"file": ("g.csv", b"record_id,email,status\n9,z@example.com,comp\n", "text/csv")},
        headers={"X-CSRF-Token": csrf(client)},
    ).json()["data"]["id"]
    process(client, second_job)

    everything = client.get(f"/api/v1/datasets/{dataset_id}/processed-records").json()["data"]
    assert everything["total"] == 3

    narrowed = client.get(
        f"/api/v1/datasets/{dataset_id}/processed-records", params={"job_id": job_id}
    ).json()["data"]
    assert narrowed["total"] == 2
    assert all(row["job_id"] == job_id for row in narrowed["items"])


def test_a_job_already_being_processed_cannot_be_queued_again(client):
    sign_in(client)
    _, job_id = setup_job(client)

    from app.database.session import get_session_factory
    from app.models import IngestionJob

    session = get_session_factory()()
    job = session.get(IngestionJob, __import__("uuid").UUID(job_id))
    job.status = "PROCESSING"
    session.commit()
    session.close()

    response = client.post(
        f"/api/v1/ingestions/{job_id}/process", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "JOB_RUNNING"
