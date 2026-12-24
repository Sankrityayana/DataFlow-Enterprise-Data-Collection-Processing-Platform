import pytest

from app import worker
from app.core.storage import LocalStorage
from app.database.session import get_session_factory
from app.models import IngestionJob, RawRecord, User, ValidationIssue
from app.services import datasets as dataset_service
from app.services import ingestion as ingestion_service
from app.services import schemas as schema_service
from app.services import validation as validation_service

DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True, "unique": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "start", "type": "date", "required": False},
        {"name": "end", "type": "date", "required": False},
    ],
    "rules": [{"type": "date_order", "fields": ["start", "end"]}],
}

GOOD = b"record_id,email\n1,a@example.com\n2,b@example.com\n"
BAD = b"record_id,email\n1,a@example.com\nx,not-an-email\n1,\n"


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


def run(session, owner, dataset, storage, content):
    job, _ = ingestion_service.submit_upload(session, owner, dataset, "f.csv", content, storage)
    worker.process_all(session)
    session.refresh(job)
    return job


def test_a_clean_batch_leaves_the_job_completed(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, GOOD)
    assert job.status == "COMPLETED"
    assert job.rejected_records == 0
    assert job.processed_records == 2
    assert session.query(ValidationIssue).count() == 0


def test_a_bad_batch_marks_the_job_and_rejects_records(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, BAD)
    assert job.status == "COMPLETED_WITH_ERRORS"
    assert job.processed_records == 3
    assert job.rejected_records == 2


def test_issues_are_stored_with_the_field_and_value(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, BAD)
    issues = session.query(ValidationIssue).filter_by(job_id=job.id).all()
    codes = {issue.error_code for issue in issues}
    assert "TYPE_MISMATCH" in codes
    assert "FORMAT_INVALID" in codes
    assert "REQUIRED_FIELD_MISSING" in codes
    assert any(issue.original_value == "not-an-email" for issue in issues)


def test_each_record_gets_a_status(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, BAD)
    statuses = [
        record.validation_status
        for record in session.query(RawRecord)
        .filter_by(job_id=job.id)
        .order_by(RawRecord.row_number)
    ]
    assert statuses == ["VALID", "INVALID", "INVALID"]


def test_a_repeated_unique_value_is_flagged_on_the_second_record(world):
    session, owner, dataset, storage = world
    job = run(
        session, owner, dataset, storage, b"record_id,email\n7,a@example.com\n7,b@example.com\n"
    )
    issues = (
        session.query(ValidationIssue).filter_by(job_id=job.id, error_code="DUPLICATE_VALUE").all()
    )
    assert len(issues) == 1
    duplicate_record = session.get(RawRecord, issues[0].raw_record_id)
    assert duplicate_record.row_number == 2


def test_a_cross_field_violation_reaches_the_database(world):
    session, owner, dataset, storage = world
    job = run(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,start,end\n1,a@example.com,2026-03-01,2026-02-01\n",
    )
    codes = [
        issue.error_code for issue in session.query(ValidationIssue).filter_by(job_id=job.id).all()
    ]
    assert "CROSS_FIELD_VIOLATION" in codes


def test_the_job_remembers_the_schema_version_it_used(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, GOOD)
    assert job.schema_version == 1
    schema_service.create_version(session, dataset, owner, DEFINITION)
    assert session.get(IngestionJob, job.id).schema_version == 1


def test_the_report_counts_reconcile(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, BAD)
    summary = validation_service.report(session, job)
    assert summary["issues"]["total"] == sum(summary["issues"]["by_severity"].values())
    assert summary["records"]["INVALID"] == job.rejected_records
    assert summary["records"]["VALID"] + summary["records"]["INVALID"] == job.processed_records


def test_an_undeclared_column_warns_without_rejecting(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, b"record_id,email,extra\n1,a@example.com,x\n")
    assert job.rejected_records == 0
    record = session.query(RawRecord).filter_by(job_id=job.id).one()
    assert record.validation_status == "WARNING"
    codes = [issue.error_code for issue in session.query(ValidationIssue).filter_by(job_id=job.id)]
    assert codes == ["UNEXPECTED_FIELD"]


def test_validating_a_job_for_a_missing_dataset_is_a_404(world):
    from uuid import uuid4

    from app.database.session import get_engine

    if get_engine().dialect.name != "sqlite":
        pytest.skip("foreign keys stop the row pointing at a missing dataset")

    from app.core.exceptions import ServiceError

    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, GOOD)
    job.dataset_id = uuid4()
    with pytest.raises(ServiceError):
        validation_service.validate_job(session, job)


def test_a_blank_unique_value_is_not_treated_as_a_duplicate(world):
    session, owner, dataset, storage = world
    job = run(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email\n,a@example.com\n,b@example.com\n",
    )
    duplicates = (
        session.query(ValidationIssue)
        .filter_by(job_id=job.id, error_code="DUPLICATE_VALUE")
        .count()
    )
    assert duplicates == 0


def test_revalidating_a_job_replaces_its_issues(world):
    session, owner, dataset, storage = world
    job = run(session, owner, dataset, storage, BAD)
    first = session.query(ValidationIssue).filter_by(job_id=job.id).count()
    validation_service.validate_job(session, job)
    assert session.query(ValidationIssue).filter_by(job_id=job.id).count() == first


def test_a_job_is_claimed_before_validation_runs(world, monkeypatch):
    from app.services import validation as validation_module

    session, owner, dataset, storage = world
    seen = {}
    original = validation_module.validate_job

    def spy(session_, job_, *args):
        seen["status"] = job_.status
        return original(session_, job_, *args)

    monkeypatch.setattr(validation_module, "validate_job", spy)
    job = run(session, owner, dataset, storage, GOOD)
    assert seen["status"] == "PROCESSING"
    assert job.status == "COMPLETED"


def test_a_processing_failure_marks_the_job_failed(world, monkeypatch):
    from app.core.exceptions import ServiceError
    from app.services import validation as validation_module

    session, owner, dataset, storage = world

    def explode(session_, job_, *args):
        raise ServiceError("SCHEMA_NOT_FOUND", "no schema with that version", 404)

    monkeypatch.setattr(validation_module, "validate_job", explode)
    job, _ = ingestion_service.submit_upload(session, owner, dataset, "f.csv", GOOD, storage)
    worker.process_all(session)
    session.refresh(job)

    assert job.status == "FAILED"
    assert "processing failed" in job.error_message
