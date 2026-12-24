from app.core.storage import LocalStorage
from app.database.session import get_session_factory
from app.models import ProcessedRecord, RawRecord, User
from app.services import datasets as dataset_service
from app.services import ingestion as ingestion_service
from app.services import pipeline
from app.services import schemas as schema_service
from app.services.chunks import chunked_records

DEFINITION = {"fields": [{"name": "record_id", "type": "integer", "required": True}]}
CSV = b"record_id\n1\n2\n3\n4\n5\n"


def make_job(session, storage):
    owner = User(email="chunks@example.com", password_hash="x", role="OPERATOR", is_active=True)
    session.add(owner)
    session.commit()
    dataset = dataset_service.create(session, owner, "chunks", "", "CSV")
    schema_service.create_version(session, dataset, owner, DEFINITION)
    job, _ = ingestion_service.submit_upload(session, owner, dataset, "f.csv", CSV, storage)
    return job


def test_chunks_cover_every_record_once_in_order():
    session = get_session_factory()()
    job = make_job(session, LocalStorage("/tmp/chunk-test"))

    sizes = [len(chunk) for chunk in chunked_records(session, job, 2)]
    assert sizes == [2, 2, 1]

    numbers = [record.row_number for chunk in chunked_records(session, job, 2) for record in chunk]
    assert numbers == [1, 2, 3, 4, 5]
    session.close()


def test_no_batch_size_returns_everything_at_once():
    session = get_session_factory()()
    job = make_job(session, LocalStorage("/tmp/chunk-test"))
    chunks = list(chunked_records(session, job, None))
    assert [len(chunk) for chunk in chunks] == [5]
    session.close()


def test_processing_in_small_batches_gives_the_same_result():
    session = get_session_factory()()
    job = make_job(session, LocalStorage("/tmp/chunk-test"))

    pipeline.run_job(session, job, batch_size=2)
    session.refresh(job)

    assert job.status == "COMPLETED"
    assert job.processed_records == 5
    assert session.query(RawRecord).filter_by(job_id=job.id).count() == 5
    assert session.query(ProcessedRecord).filter_by(job_id=job.id).count() == 5
    session.close()


def test_progress_is_written_after_each_batch(monkeypatch):
    from app.services import validation as validation_module

    session = get_session_factory()()
    job = make_job(session, LocalStorage("/tmp/chunk-test"))

    seen = []
    original = validation_module.chunked_records

    def spy(session_, job_, batch_size):
        for chunk in original(session_, job_, batch_size):
            seen.append(job_.processed_records)
            yield chunk

    monkeypatch.setattr(validation_module, "chunked_records", spy)
    pipeline.run_job(session, job, batch_size=2)

    # Before each batch the counter shows what the previous batches committed.
    assert seen == [0, 2, 4]
    session.close()
