import pytest

from app import worker
from app.core.storage import LocalStorage
from app.database.session import get_session_factory
from app.models import (
    CleaningRule,
    ProcessedRecord,
    RawRecord,
    TransformationLog,
    User,
    ValidationIssue,
)
from app.services import cleaning_rules as rule_service
from app.services import datasets as dataset_service
from app.services import ingestion as ingestion_service
from app.services import processing as processing_service
from app.services import schemas as schema_service

DEFINITION = {
    "fields": [
        {"name": "record_id", "type": "integer", "required": True},
        {"name": "email", "type": "email", "required": True},
        {"name": "status", "type": "string"},
    ]
}
CSV = b"record_id,email,status\n1,a@example.com,comp\n2,b@example.com,COMP\n"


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


def upload(session, owner, dataset, storage, content=CSV):
    job, _ = ingestion_service.submit_upload(session, owner, dataset, "f.csv", content, storage)
    worker.process_all(session)
    session.refresh(job)
    return job


def add_rule(session, dataset, owner, field, operation, configuration=None, active=True):
    rule = rule_service.create(
        session, dataset, owner, f"{operation} {field}", field, operation, configuration or {}
    )
    if not active:
        rule_service.update(session, rule, None, None, False)
    return rule


def classifications(session, job):
    return [
        row.classification
        for row in session.query(ProcessedRecord)
        .filter_by(job_id=job.id)
        .order_by(ProcessedRecord.created_at)
    ]


def test_a_record_no_rule_touched_is_valid(world):
    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    summary = processing_service.process_job(session, job)
    assert summary["valid"] == 2
    assert summary["corrected"] == 0
    assert session.query(TransformationLog).count() == 0


def test_a_trim_rule_corrects_a_value_and_logs_it(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "trim")
    job = upload(
        session, owner, dataset, storage, b"record_id,email,status\n1, a@example.com ,comp\n"
    )
    summary = processing_service.process_job(session, job)
    assert summary["corrected"] == 1

    log = session.query(TransformationLog).one()
    assert log.field_name == "email"
    assert log.original_value == " a@example.com "
    assert log.corrected_value == "a@example.com"


def test_an_inactive_rule_is_not_applied(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "trim", active=False)
    job = upload(
        session, owner, dataset, storage, b"record_id,email,status\n1, a@example.com ,comp\n"
    )
    summary = processing_service.process_job(session, job)
    assert summary["corrected"] == 0
    assert summary["valid"] == 1


def test_rules_apply_in_sequence_order(world):
    session, owner, dataset, storage = world
    # upper then map: "abc" -> "ABC" -> "X". In the other order the map sees "abc", misses,
    # and the result is "ABC". A trim before a map would not distinguish them, because
    # value_map strips its own lookup key.
    add_rule(session, dataset, owner, "status", "case", {"mode": "upper"})
    add_rule(session, dataset, owner, "status", "value_map", {"aliases": {"ABC": "X"}})
    job = upload(session, owner, dataset, storage, b"record_id,email,status\n1,a@example.com,abc\n")
    processing_service.process_job(session, job)
    processed = session.query(ProcessedRecord).one()
    assert processed.processed_payload["status"] == "X"


def test_a_record_still_failing_after_cleaning_is_quarantined(world):
    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage, b"record_id,email,status\n1,not-an-email,comp\n")
    summary = processing_service.process_job(session, job)
    assert summary["quarantined"] == 1
    assert classifications(session, job) == ["QUARANTINED"]


def test_the_default_duplicate_policy_quarantines_the_later_row(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "dedupe", {"keys": ["email"]})
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    summary = processing_service.process_job(session, job)
    assert summary["quarantined"] == 1
    assert summary["valid"] == 1


def test_keep_first_records_the_later_row_as_rejected(world):
    session, owner, dataset, storage = world
    add_rule(
        session, dataset, owner, "email", "dedupe", {"keys": ["email"], "policy": "KEEP_FIRST"}
    )
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    summary = processing_service.process_job(session, job)
    assert summary["dropped"] == 1
    # The row is still written: a record that vanished could not be told from one that was
    # never processed.
    assert session.query(ProcessedRecord).count() == 2
    assert summary["rejected"] == 1
    assert session.query(ValidationIssue).count() == 0


def test_reject_new_records_the_reason(world):
    session, owner, dataset, storage = world
    add_rule(
        session, dataset, owner, "email", "dedupe", {"keys": ["email"], "policy": "REJECT_NEW"}
    )
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    processing_service.process_job(session, job)
    rejected = session.query(ProcessedRecord).filter_by(classification="REJECTED").one()
    assert "email" in rejected.reason


def test_reject_new_stores_the_later_row_as_rejected(world):
    session, owner, dataset, storage = world
    add_rule(
        session, dataset, owner, "email", "dedupe", {"keys": ["email"], "policy": "REJECT_NEW"}
    )
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    summary = processing_service.process_job(session, job)
    assert summary["rejected"] == 1


def test_dedupe_compares_only_its_configured_keys(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "dedupe", {"keys": ["email"]})
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    summary = processing_service.process_job(session, job)
    # The rows differ in status and record_id, but the key is email alone.
    assert summary["quarantined"] == 1


def test_processing_twice_does_not_stack_duplicate_reasons(world):
    session, owner, dataset, storage = world
    add_rule(
        session, dataset, owner, "email", "dedupe", {"keys": ["email"], "policy": "REJECT_NEW"}
    )
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    processing_service.process_job(session, job)
    processing_service.process_job(session, job)
    assert session.query(ProcessedRecord).count() == 2
    assert session.query(ValidationIssue).count() == 0


def test_processing_twice_replaces_the_results(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "trim")
    job = upload(session, owner, dataset, storage, b"record_id,email,status\n1, a@example.com ,x\n")
    processing_service.process_job(session, job)
    processing_service.process_job(session, job)
    assert session.query(ProcessedRecord).count() == 1
    assert session.query(TransformationLog).count() == 1


def test_a_rule_for_a_field_the_record_lacks_is_skipped(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "status", "trim")
    job = upload(session, owner, dataset, storage, b"record_id,email\n1,a@example.com\n")
    summary = processing_service.process_job(session, job)
    assert summary["total_records"] == 1
    assert summary["corrected"] == 0


def test_a_job_that_has_not_been_validated_is_refused(world):
    from app.core.exceptions import ServiceError

    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    job.status = "PROCESSING"
    session.commit()
    with pytest.raises(ServiceError) as caught:
        processing_service.process_job(session, job)
    assert caught.value.code == "JOB_NOT_READY"


def test_processing_a_job_whose_dataset_is_gone_is_a_404(world):
    from uuid import uuid4

    from app.database.session import get_engine

    if get_engine().dialect.name != "sqlite":
        pytest.skip("foreign keys stop the row pointing at a missing dataset")

    from app.core.exceptions import ServiceError

    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    job.dataset_id = uuid4()
    with pytest.raises(ServiceError):
        processing_service.process_job(session, job)


def test_the_summary_matches_the_stored_rows(world):
    session, owner, dataset, storage = world
    add_rule(session, dataset, owner, "email", "trim")
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1, a@example.com ,x\n2,b@example.com,y\n",
    )
    processing_service.process_job(session, job)
    summary = processing_service.summary(session, job)
    assert summary["processed"] == 2
    assert sum(summary["by_classification"].values()) == 2
    assert summary["transformations"] == 1


def test_the_report_carries_the_processing_summary(world):
    from app.services import validation as validation_service

    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    processing_service.process_job(session, job)
    report = validation_service.report(session, job)
    assert report["processing"]["processed"] == 2


def test_a_deleted_rule_leaves_its_transformation_log(world):
    session, owner, dataset, storage = world
    rule = add_rule(session, dataset, owner, "email", "trim")
    job = upload(session, owner, dataset, storage, b"record_id,email,status\n1, a@example.com ,x\n")
    processing_service.process_job(session, job)
    rule_service.delete(session, rule)
    log = session.query(TransformationLog).one()
    assert log.rule_id is None
    assert log.corrected_value == "a@example.com"


def test_processed_records_link_back_to_their_raw_record(world):
    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    processing_service.process_job(session, job)
    processed = session.query(ProcessedRecord).first()
    raw = session.get(RawRecord, processed.raw_record_id)
    assert raw.job_id == job.id
    assert session.get(CleaningRule, processed.id) is None


def test_a_raw_record_cannot_be_processed_twice_in_one_job(world):
    from sqlalchemy.exc import IntegrityError

    from app.models import ProcessedRecord

    session, owner, dataset, storage = world
    job = upload(session, owner, dataset, storage)
    processing_service.process_job(session, job)
    existing = session.query(ProcessedRecord).first()

    session.add(
        ProcessedRecord(
            raw_record_id=existing.raw_record_id,
            dataset_id=dataset.id,
            job_id=job.id,
            processed_payload=existing.processed_payload,
            classification="VALID",
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_a_long_reason_is_capped_to_the_column_width(world):
    session, owner, dataset, storage = world
    long_a, long_b = "a" * 200, "b" * 200
    schema_service.create_version(
        session,
        dataset,
        owner,
        {"fields": [{"name": long_a, "type": "string"}, {"name": long_b, "type": "string"}]},
    )
    rule_service.create(
        session,
        dataset,
        owner,
        "dedupe",
        long_a,
        "dedupe",
        {"keys": [long_a, long_b], "policy": "REJECT_NEW"},
    )
    job = upload(session, owner, dataset, storage, f"{long_a},{long_b}\nx,y\nx,y\n".encode())
    processing_service.process_job(session, job)
    rejected = session.query(ProcessedRecord).filter_by(classification="REJECTED").one()
    assert len(rejected.reason) == 300


def test_the_two_rejecting_policies_leave_different_reasons(world):
    session, owner, dataset, storage = world
    add_rule(
        session, dataset, owner, "email", "dedupe", {"keys": ["email"], "policy": "KEEP_FIRST"}
    )
    job = upload(
        session,
        owner,
        dataset,
        storage,
        b"record_id,email,status\n1,a@example.com,x\n2,a@example.com,y\n",
    )
    processing_service.process_job(session, job)
    first_reason = session.query(ProcessedRecord).filter_by(classification="REJECTED").one().reason

    rule = session.query(CleaningRule).one()
    rule_service.update(session, rule, None, {"keys": ["email"], "policy": "REJECT_NEW"}, None)
    processing_service.process_job(session, job)
    second_reason = session.query(ProcessedRecord).filter_by(classification="REJECTED").one().reason
    assert first_reason != second_reason
    assert "kept" in first_reason
    assert "rejected" in second_reason
