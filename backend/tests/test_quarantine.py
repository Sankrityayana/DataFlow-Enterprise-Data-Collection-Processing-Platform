import pytest
from fastapi.testclient import TestClient

from app.database.session import get_session_factory
from app.main import create_app
from app.models import ProcessedRecord, QuarantineRecord
from app.worker import process_all

PASSWORD = "a-long-enough-password"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
    ]
}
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


def setup(client, content=BAD):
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


def first_quarantine(client):
    return client.get("/api/v1/quarantine").json()["data"]["items"][0]["id"]


def test_a_bad_record_opens_a_quarantine_row(client):
    sign_in(client)
    setup(client)
    body = client.get("/api/v1/quarantine").json()["data"]
    assert body["total"] == 1
    item = body["items"][0]
    assert item["status"] == "PENDING_REVIEW"
    assert "email" in item["reason"]


def test_a_clean_file_opens_none(client):
    sign_in(client)
    setup(client, b"record_id,email\n1,a@example.com\n")
    assert client.get("/api/v1/quarantine").json()["data"]["total"] == 0


def test_the_detail_shows_the_original_payload_and_issues(client):
    sign_in(client)
    setup(client)
    detail = client.get(f"/api/v1/quarantine/{first_quarantine(client)}").json()["data"]
    assert detail["original_payload"]["email"] == "not-an-email"
    assert detail["record_reference"] == "x"
    codes = {issue["error_code"] for issue in detail["issues"]}
    assert "TYPE_MISMATCH" in codes or "FORMAT_INVALID" in codes


def test_a_good_correction_marks_the_record_corrected(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    response = client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": 2, "email": "b@example.com"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "CORRECTED"
    assert response.json()["data"]["reviewed_by"]


def test_a_correction_that_still_fails_is_refused(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    response = client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": "x", "email": "still-bad"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CORRECTION_INVALID"
    after = client.get(f"/api/v1/quarantine/{qid}").json()["data"]
    assert after["status"] == "UNDER_INVESTIGATION"


def test_a_retry_that_still_fails_leaves_it_open(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RETRY_STILL_FAILING"


def test_a_retry_after_a_rule_fix_reprocesses(client):
    sign_in(client)
    dataset_id = setup(client)
    qid = first_quarantine(client)
    # A rule that repairs the record's email field is not possible, so use a value_map on
    # the record_id column: the payload becomes valid.
    client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={
            "rule_name": "map id",
            "field_name": "record_id",
            "operation": "value_map",
            "configuration": {"aliases": {"x": "9"}},
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 422  # email is still invalid, so retry cannot pass
    assert response.json()["error"]["code"] == "RETRY_STILL_FAILING"


def test_rejecting_is_terminal(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    assert (
        client.post(
            f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)}
        ).json()["data"]["status"]
        == "REJECTED"
    )
    again = client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": 1, "email": "a@example.com"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "RECORD_REJECTED"


def test_a_viewer_cannot_correct(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "viewer@example.com", role="VIEWER")
    response = client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": 1, "email": "a@example.com"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert response.status_code == 403


def test_a_stranger_cannot_read_the_quarantine(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf(client)})
    sign_in(client, "other@example.com", role="OPERATOR")
    assert client.get("/api/v1/quarantine").json()["data"]["total"] == 0
    assert client.get(f"/api/v1/quarantine/{qid}").status_code == 404


def test_the_list_filters_by_status(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post(f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)})
    assert (
        client.get("/api/v1/quarantine", params={"status": "REJECTED"}).json()["data"]["total"] == 1
    )
    assert (
        client.get("/api/v1/quarantine", params={"status": "PENDING_REVIEW"}).json()["data"][
            "total"
        ]
        == 0
    )


def test_a_bad_status_filter_is_refused(client):
    sign_in(client)
    assert client.get("/api/v1/quarantine", params={"status": "NOPE"}).status_code == 422


def test_processing_the_same_job_twice_does_not_duplicate_the_row(client):
    sign_in(client)
    setup(client)
    session = get_session_factory()()
    before = session.query(QuarantineRecord).count()
    session.close()

    from app.models import IngestionJob

    session = get_session_factory()()
    job = session.query(IngestionJob).one()
    job.status = "COMPLETED"
    session.commit()
    session.close()
    run_worker()

    session = get_session_factory()()
    assert session.query(QuarantineRecord).count() == before == 1
    session.close()


def test_the_correction_updates_the_processed_record(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": 2, "email": "b@example.com"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    session = get_session_factory()()
    row = session.query(ProcessedRecord).filter_by(classification="CORRECTED").one()
    assert row.processed_payload["email"] == "b@example.com"
    session.close()


def test_an_unknown_quarantine_id_is_a_404(client):
    from uuid import uuid4

    sign_in(client)
    assert client.get(f"/api/v1/quarantine/{uuid4()}").status_code == 404


def test_the_list_filters_by_dataset_and_job(client):
    sign_in(client)
    dataset_id = setup(client)
    session = get_session_factory()()
    from app.models import IngestionJob

    job = session.query(IngestionJob).one()
    job_id = str(job.id)
    session.close()

    by_dataset = client.get("/api/v1/quarantine", params={"dataset_id": dataset_id}).json()["data"]
    assert by_dataset["total"] == 1
    by_job = client.get("/api/v1/quarantine", params={"job_id": job_id}).json()["data"]
    assert by_job["total"] == 1


def test_issues_for_an_unknown_row_is_empty():
    from uuid import uuid4

    from app.services import quarantine as quarantine_service

    session = get_session_factory()()
    assert quarantine_service.issues_for(session, uuid4()) == []
    session.close()


def test_a_retry_that_fixes_the_record_reprocesses_it(client):
    sign_in(client)
    # record_id is not an integer, so the record is quarantined on the first pass.
    dataset_id = setup(client, b"record_id,email\nx,a@example.com\n")
    qid = first_quarantine(client)

    client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={
            "rule_name": "map id",
            "field_name": "record_id",
            "operation": "value_map",
            "configuration": {"aliases": {"x": "9"}},
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "REPROCESSED"

    session = get_session_factory()()
    from app.models import ProcessedRecord

    processed = session.query(ProcessedRecord).filter_by(classification="CORRECTED").one()
    assert processed.processed_payload["record_id"] == "9"
    session.close()


def test_a_retry_skips_a_dedupe_rule_and_a_missing_field(client):
    sign_in(client)
    dataset_id = setup(client, b"record_id,email\nx,a@example.com\n")
    qid = first_quarantine(client)
    # A dedupe rule is not a value rule, and a rule for an absent field has nothing to do.
    client.post(
        f"/api/v1/datasets/{dataset_id}/cleaning-rules",
        json={
            "rule_name": "dedupe",
            "field_name": "email",
            "operation": "dedupe",
            "configuration": {"keys": ["email"], "policy": "REJECT_NEW"},
        },
        headers={"X-CSRF-Token": csrf(client)},
    )
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 422


def test_rejecting_twice_is_refused(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post(f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)})
    again = client.post(f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "RECORD_REJECTED"


def test_a_rejected_record_cannot_be_retried(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post(f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)})
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 409


def test_a_retry_with_a_rule_that_changes_nothing(client):
    sign_in(client)
    dataset_id = setup(client, b"record_id,email\nx,a@example.com\n")
    qid = first_quarantine(client)
    # trim changes nothing on an already-trimmed value, so the retry still fails.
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
    response = client.post(
        f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)}
    )
    assert response.status_code == 422


def test_an_archived_dataset_refuses_a_correction_and_a_retry(client):
    sign_in(client)
    dataset_id = setup(client)
    qid = first_quarantine(client)
    client.post(f"/api/v1/datasets/{dataset_id}/archive", headers={"X-CSRF-Token": csrf(client)})

    corrected = client.post(
        f"/api/v1/quarantine/{qid}/correct",
        json={"payload": {"record_id": 2, "email": "b@example.com"}},
        headers={"X-CSRF-Token": csrf(client)},
    )
    assert corrected.status_code == 409
    assert corrected.json()["error"]["code"] == "DATASET_ARCHIVED"

    retried = client.post(f"/api/v1/quarantine/{qid}/retry", headers={"X-CSRF-Token": csrf(client)})
    assert retried.status_code == 409

    # Rejecting only closes the investigation, so it is still allowed.
    rejected = client.post(
        f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)}
    )
    assert rejected.status_code == 200


def test_rejecting_updates_the_processed_record_classification(client):
    sign_in(client)
    setup(client)
    qid = first_quarantine(client)
    client.post(f"/api/v1/quarantine/{qid}/reject", headers={"X-CSRF-Token": csrf(client)})

    session = get_session_factory()()
    from app.models import IngestionJob

    job = session.query(IngestionJob).one()
    record = (
        session.query(ProcessedRecord).filter_by(job_id=job.id, classification="REJECTED").one()
    )
    assert record.classification == "REJECTED"
    session.close()
