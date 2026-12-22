import pytest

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
    return ingestion_service.submit_csv(session, owner, dataset, filename, content, storage, key)


def test_a_valid_file_creates_a_job_and_its_rows(world):
    session, owner, dataset, storage = world
    job, replayed = submit(session, owner, dataset, storage)
    assert replayed is False
    assert job.status == "COMPLETED"
    assert job.total_records == 2
    assert job.processed_records == 2
    rows = session.query(RawRecord).filter_by(job_id=job.id).all()
    assert len(rows) == 2
    assert rows[0].payload["email"] == "a@example.com"
    assert rows[0].record_reference == "1"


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
