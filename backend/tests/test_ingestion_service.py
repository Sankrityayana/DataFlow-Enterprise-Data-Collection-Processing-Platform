import json

import pytest

from app import worker
from app.core.exceptions import ServiceError
from app.core.storage import LocalStorage
from app.database.session import get_session_factory
from app.models import RawRecord, User
from app.services import datasets as dataset_service
from app.services import ingestion as ingestion_service
from app.services import schemas as schema_service

CSV = b"record_id,email,amount\n1,a@example.com,10\n2,b@example.com,20\n"
DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "amount", "type": "decimal", "required": False},
    ]
}


@pytest.fixture
def world(tmp_path):
    session = get_session_factory()()
    owner = User(email="owner@example.com", password_hash="x", role="OPERATOR", is_active=True)
    session.add(owner)
    session.commit()
    dataset = dataset_service.create(session, owner, "sales", "", "CSV")
    schema_service.create_version(session, dataset, owner, DEFINITION)
    yield session, owner, dataset, LocalStorage(tmp_path)
    session.close()


def submit(session, owner, dataset, storage, content=CSV, filename="upload.csv", key=None):
    return ingestion_service.submit_upload(session, owner, dataset, filename, content, storage, key)


def test_a_valid_file_queues_a_job_and_stores_its_rows(world):
    session, owner, dataset, storage = world
    job, replayed = submit(session, owner, dataset, storage)
    assert replayed is False
    assert job.status == "QUEUED"
    assert job.total_records == 2
    assert job.processed_records == 0
    rows = session.query(RawRecord).filter_by(job_id=job.id).order_by(RawRecord.row_number).all()
    assert len(rows) == 2
    assert rows[0].payload["email"] == "a@example.com"
    assert rows[0].record_reference == "1"

    worker.process_all(session)
    session.refresh(job)
    assert job.status == "COMPLETED"
    assert job.processed_records == 2


def test_the_file_is_stored_and_the_digest_recorded(world):
    session, owner, dataset, storage = world
    job, _ = submit(session, owner, dataset, storage)
    assert storage.exists(job.storage_key)
    assert len(job.content_sha256) == 64


def test_an_archived_dataset_refuses_ingestion(world):
    session, owner, dataset, storage = world
    dataset_service.archive(session, dataset)
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage)
    assert caught.value.code == "DATASET_ARCHIVED"


def test_a_dataset_without_a_schema_refuses_ingestion(world):
    session, owner, dataset, storage = world
    fresh = dataset_service.create(session, owner, "no-schema", "", "CSV")
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, fresh, storage)
    assert caught.value.code == "SCHEMA_REQUIRED"


def test_an_empty_file_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, content=b"")
    assert caught.value.code == "EMPTY_FILE"


def test_an_oversized_file_names_the_limit(world, monkeypatch):
    session, owner, dataset, storage = world
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "10")
    from app.core.settings import get_settings

    get_settings.cache_clear()
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage)
    assert caught.value.code == "FILE_TOO_LARGE"
    assert "10" in caught.value.message


def test_a_non_csv_suffix_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, filename="upload.xlsx")
    assert caught.value.code == "UNSUPPORTED_FILE"


def test_a_binary_file_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, content=b"id\x00\x01\x02")
    assert caught.value.code == "BINARY_FILE"


def test_a_missing_required_column_names_it(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, content=b"record_id,amount\n1,10\n")
    assert caught.value.code == "MISSING_COLUMNS"
    assert "email" in caught.value.message


def test_replaying_the_key_returns_the_original_job(world):
    session, owner, dataset, storage = world
    first, replayed = submit(session, owner, dataset, storage, key="abc")
    again, replayed_again = submit(session, owner, dataset, storage, key="abc")
    assert replayed is False
    assert replayed_again is True
    assert again.id == first.id


def test_without_a_key_the_same_file_is_ingested_twice(world):
    session, owner, dataset, storage = world
    first, _ = submit(session, owner, dataset, storage)
    second, replayed = submit(session, owner, dataset, storage)
    assert replayed is False
    assert second.id != first.id


def test_jobs_can_be_listed_for_a_dataset(world):
    session, owner, dataset, storage = world
    submit(session, owner, dataset, storage)
    rows, total = ingestion_service.list_jobs(session, [dataset.id])
    assert total == 1
    assert rows[0].dataset_id == dataset.id


def test_no_visible_datasets_means_no_jobs(world):
    session, owner, dataset, storage = world
    submit(session, owner, dataset, storage)
    rows, total = ingestion_service.list_jobs(session, [])
    assert (rows, total) == ([], 0)


def test_paging_past_the_end_returns_nothing(world):
    session, owner, dataset, storage = world
    submit(session, owner, dataset, storage)
    rows, total = ingestion_service.list_jobs(session, [dataset.id], limit=1, offset=1)
    assert total == 1
    assert rows == []


def test_an_overlong_idempotency_key_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, key="k" * 201)
    assert caught.value.code == "IDEMPOTENCY_KEY_TOO_LONG"
    assert caught.value.status == 422


def test_an_overlong_filename_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, filename="a" * 297 + ".csv")
    assert caught.value.code == "FILENAME_TOO_LONG"
    assert caught.value.status == 422


def test_a_racing_idempotency_key_is_a_conflict_not_a_crash(world):
    from app.models import IdempotencyKey

    session, owner, dataset, storage = world
    # Simulates the loser of a race: the key exists but carries no job yet.
    session.add(IdempotencyKey(user_id=owner.id, key="raced", job_id=None))
    session.commit()
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, key="raced")
    assert caught.value.code == "IDEMPOTENCY_CONFLICT"
    assert caught.value.status == 409


JSON_BODY = (
    b'[{"record_id": 1, "email": "a@example.com"}, {"record_id": 2, "email": "b@example.com"}]'
)


def test_a_json_file_creates_a_job_and_its_rows(world):
    session, owner, dataset, storage = world
    job, replayed = submit(
        session, owner, dataset, storage, content=JSON_BODY, filename="upload.json"
    )
    assert replayed is False
    assert job.source_type == "JSON"
    assert job.total_records == 2
    rows = session.query(RawRecord).filter_by(job_id=job.id).order_by(RawRecord.row_number).all()
    assert rows[0].payload["email"] == "a@example.com"
    assert rows[0].payload["record_id"] == 1


def test_a_json_file_missing_a_required_column_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        submit(session, owner, dataset, storage, content=b'[{"record_id": 1}]', filename="u.json")
    assert caught.value.code == "MISSING_COLUMNS"
    assert "email" in caught.value.message


def test_submitted_records_create_a_job(world):
    session, owner, dataset, storage = world
    records = [{"record_id": 9, "email": "z@example.com"}]
    job, replayed = ingestion_service.submit_records(
        session, owner, dataset, records, "external_app", storage
    )
    assert replayed is False
    assert job.source_type == "API"
    assert job.source_reference == "external_app"
    assert job.total_records == 1


def test_an_api_submission_is_stored_like_a_file(world):
    session, owner, dataset, storage = world
    job, _ = ingestion_service.submit_records(
        session, owner, dataset, [{"record_id": 1, "email": "a@example.com"}], "app", storage
    )
    assert storage.exists(job.storage_key)
    # Content, not just existence: an empty object would pass an existence check.
    assert json.loads(storage.get(job.storage_key)) == [{"record_id": 1, "email": "a@example.com"}]


def test_an_empty_record_list_is_refused(world):
    session, owner, dataset, storage = world
    with pytest.raises(ServiceError) as caught:
        ingestion_service.submit_records(session, owner, dataset, [], "app", storage)
    assert caught.value.code == "NO_ROWS"


def test_the_per_request_record_cap_is_enforced(world):
    session, owner, dataset, storage = world
    too_many = [{"record_id": i, "email": "a@example.com"} for i in range(1001)]
    with pytest.raises(ServiceError) as caught:
        ingestion_service.submit_records(session, owner, dataset, too_many, "app", storage)
    assert caught.value.code == "TOO_MANY_RECORDS"


def test_api_records_are_idempotent(world):
    session, owner, dataset, storage = world
    records = [{"record_id": 1, "email": "a@example.com"}]
    first, _ = ingestion_service.submit_records(
        session, owner, dataset, records, "app", storage, "k1"
    )
    again, replayed = ingestion_service.submit_records(
        session, owner, dataset, records, "app", storage, "k1"
    )
    assert replayed is True
    assert again.id == first.id


def test_a_payload_over_the_byte_limit_is_refused(world, monkeypatch):
    session, owner, dataset, storage = world
    monkeypatch.setenv("UPLOAD_MAX_BYTES", "200")
    from app.core.settings import get_settings

    get_settings.cache_clear()
    fat = [{"record_id": 1, "email": "a@example.com", "note": "x" * 400}]
    with pytest.raises(ServiceError) as caught:
        ingestion_service.submit_records(session, owner, dataset, fat, "app", storage)
    assert caught.value.code == "REQUEST_TOO_LARGE"
    assert caught.value.status == 413


def test_ingestion_and_the_worker_log_the_job(world, caplog):
    import logging

    session, owner, dataset, storage = world
    with caplog.at_level(logging.INFO):
        job, _ = submit(session, owner, dataset, storage)
        worker.process_all(session)

    messages = [record.getMessage() for record in caplog.records]
    # The job id is what makes a log line findable; without it the line is noise.
    assert any("ingestion queued" in message and str(job.id) in message for message in messages)
    assert any("worker finished" in message and str(job.id) in message for message in messages)
