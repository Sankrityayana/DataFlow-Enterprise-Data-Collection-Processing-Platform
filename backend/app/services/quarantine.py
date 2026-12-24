from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import (
    Dataset,
    IngestionJob,
    ProcessedRecord,
    QuarantineRecord,
    RawRecord,
    User,
)
from app.processors import cross_rules, validators
from app.processors.cleaning import apply_operation
from app.services import audit as audit_service
from app.services import schemas as schema_service
from app.services.access import dataset_access, visible_dataset_ids

# A rejected record is a decision, not a queue item: nothing reopens it.
TERMINAL = "REJECTED"


def _row(session: Session, user: User, quarantine_id) -> tuple[QuarantineRecord, RawRecord]:
    row = session.get(QuarantineRecord, quarantine_id)
    if row is None:
        raise ServiceError("QUARANTINE_NOT_FOUND", "no quarantined record with that id", 404)
    # The foreign key cascades, so a quarantine row always has its raw record.
    record = session.get(RawRecord, row.raw_record_id)
    dataset_access(session, user, record.dataset_id)
    return row, record


def list_records(
    session: Session,
    user: User,
    *,
    status: str | None = None,
    dataset_id=None,
    job_id=None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[tuple[QuarantineRecord, RawRecord]], int]:
    conditions = [RawRecord.dataset_id.in_(visible_dataset_ids(session, user))]
    if status is not None:
        conditions.append(QuarantineRecord.status == status)
    if dataset_id is not None:
        conditions.append(RawRecord.dataset_id == dataset_id)
    if job_id is not None:
        conditions.append(QuarantineRecord.job_id == job_id)

    joined = select(QuarantineRecord, RawRecord).join(
        RawRecord, RawRecord.id == QuarantineRecord.raw_record_id
    )
    total = session.scalar(
        select(func.count())
        .select_from(QuarantineRecord)
        .join(RawRecord, RawRecord.id == QuarantineRecord.raw_record_id)
        .where(*conditions)
    )
    rows = session.execute(
        joined.where(*conditions)
        .order_by(QuarantineRecord.created_at, QuarantineRecord.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [(row, record) for row, record in rows], total or 0


def issues_for(session: Session, quarantine_id) -> list:
    from app.models import ValidationIssue

    row = session.get(QuarantineRecord, quarantine_id)
    if row is None:
        return []
    return list(
        session.scalars(
            select(ValidationIssue)
            .where(
                ValidationIssue.raw_record_id == row.raw_record_id,
                ValidationIssue.job_id == row.job_id,
            )
            .order_by(ValidationIssue.error_code)
        ).all()
    )


def detail(session: Session, user: User, quarantine_id) -> dict:
    row, record = _row(session, user, quarantine_id)
    return {
        "id": row.id,
        "raw_record_id": row.raw_record_id,
        "job_id": row.job_id,
        "dataset_id": record.dataset_id,
        "record_reference": record.record_reference,
        "reason": row.reason,
        "status": row.status,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": row.reviewed_at,
        "created_at": row.created_at,
        "original_payload": record.payload,
    }


def _issues(session: Session, job: IngestionJob, dataset: Dataset, payload: dict) -> list:
    schema = schema_service.get_version(session, dataset, job.schema_version)
    fields = schema.definition.get("fields", [])
    rules = schema.definition.get("rules", [])
    return validators.validate_record(payload, fields) + cross_rules.check(payload, rules)


def _review(row: QuarantineRecord, user: User, status: str) -> None:
    row.status = status
    row.reviewed_by = user.id
    row.reviewed_at = datetime.now(UTC)


def _processed(session: Session, row: QuarantineRecord) -> ProcessedRecord | None:
    return session.scalar(
        select(ProcessedRecord).where(
            ProcessedRecord.job_id == row.job_id,
            ProcessedRecord.raw_record_id == row.raw_record_id,
        )
    )


def _accept(session: Session, row: QuarantineRecord, payload: dict) -> None:
    # The pipeline writes the processed row and the quarantine row together.
    processed = _processed(session, row)
    processed.processed_payload = payload
    processed.classification = "CORRECTED"
    processed.reason = ""


def _not_archived(dataset: Dataset) -> None:
    # Correcting or retrying rewrites the processed record, and an archived dataset is
    # frozen everywhere else. Rejecting only closes the investigation, so it is allowed.
    if dataset.status == "ARCHIVED":
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)


def correct(session: Session, user: User, quarantine_id, payload: dict) -> dict:
    row, record = _row(session, user, quarantine_id)
    if row.status == TERMINAL:
        raise ServiceError("RECORD_REJECTED", "this record was rejected permanently", 409)

    job = session.get(IngestionJob, row.job_id)
    dataset = session.get(Dataset, record.dataset_id)
    _not_archived(dataset)
    errors = [
        issue
        for issue in _issues(session, job, dataset, payload)
        if issue.severity == validators.SEVERITY_ERROR
    ]
    if errors:
        _review(row, user, "UNDER_INVESTIGATION")
        session.commit()
        raise ServiceError(
            "CORRECTION_INVALID",
            "the corrected record still fails: "
            + ", ".join(f"{issue.field_name} ({issue.error_code})" for issue in errors),
            422,
        )

    _accept(session, row, payload)
    _review(row, user, "CORRECTED")
    audit_service.record(
        session,
        user,
        "quarantine.correct",
        "quarantine_record",
        row.id,
        {"fields": sorted(payload)},
    )
    session.commit()
    return detail(session, user, row.id)


def retry(session: Session, user: User, quarantine_id) -> dict:
    row, record = _row(session, user, quarantine_id)
    if row.status == TERMINAL:
        raise ServiceError("RECORD_REJECTED", "this record was rejected permanently", 409)

    job = session.get(IngestionJob, row.job_id)
    dataset = session.get(Dataset, record.dataset_id)
    _not_archived(dataset)
    schema = schema_service.get_version(session, dataset, job.schema_version)
    fields = schema.definition.get("fields", [])
    field_types = {field["name"]: field["type"] for field in fields}

    payload = dict(record.payload)
    for rule in _active_rules(session, dataset):
        if rule.operation == "dedupe" or rule.field_name not in payload:
            continue
        cleaned, changed = apply_operation(
            rule.operation,
            rule.configuration,
            payload[rule.field_name],
            field_types.get(rule.field_name, "string"),
        )
        if changed:
            payload[rule.field_name] = cleaned

    errors = [
        issue
        for issue in _issues(session, job, dataset, payload)
        if issue.severity == validators.SEVERITY_ERROR
    ]
    if errors:
        _review(row, user, "UNDER_INVESTIGATION")
        session.commit()
        raise ServiceError(
            "RETRY_STILL_FAILING",
            "the record still fails: "
            + ", ".join(f"{issue.field_name} ({issue.error_code})" for issue in errors),
            422,
        )

    _accept(session, row, payload)
    _review(row, user, "REPROCESSED")
    audit_service.record(session, user, "quarantine.retry", "quarantine_record", row.id, {})
    session.commit()
    return detail(session, user, row.id)


def reject(session: Session, user: User, quarantine_id) -> dict:
    row, _ = _row(session, user, quarantine_id)
    if row.status == TERMINAL:
        raise ServiceError("RECORD_REJECTED", "this record is already rejected", 409)
    # The processed record has to agree with the decision, or the job report would still
    # count this record as quarantined.
    processed = _processed(session, row)
    processed.classification = "REJECTED"
    _review(row, user, TERMINAL)
    audit_service.record(session, user, "quarantine.reject", "quarantine_record", row.id, {})
    session.commit()
    return detail(session, user, row.id)


def _active_rules(session: Session, dataset: Dataset) -> list:
    from app.models import CleaningRule

    return list(
        session.scalars(
            select(CleaningRule)
            .where(CleaningRule.dataset_id == dataset.id, CleaningRule.is_active.is_(True))
            .order_by(CleaningRule.sequence, CleaningRule.id)
        ).all()
    )
