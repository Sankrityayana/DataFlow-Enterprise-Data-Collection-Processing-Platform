from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import IngestionJob, RawRecord, ValidationIssue
from app.processors import cross_rules, validators
from app.services import processing as processing_service
from app.services import schemas as schema_service
from app.services.chunks import chunked_records


def validate_job(session: Session, job: IngestionJob, batch_size: int | None = None) -> dict:
    schema = schema_service.get_version(
        session, job.dataset_id and _dataset_of(session, job), job.schema_version
    )
    fields = schema.definition.get("fields", [])
    rules = schema.definition.get("rules", [])

    # Replacing, not appending: a retry in the worker must not double every issue.
    session.execute(delete(ValidationIssue).where(ValidationIssue.job_id == job.id))

    unique_fields = [field["name"] for field in fields if field.get("unique")]
    seen: dict[str, set] = defaultdict(set)
    processed = 0
    rejected = 0

    for records in chunked_records(session, job, batch_size):
        for record in records:
            issues = validators.validate_record(record.payload, fields)
            issues.extend(cross_rules.check(record.payload, rules))

            for name in unique_fields:
                value = record.payload.get(name)
                if validators._blank(value):
                    continue
                marker = str(value).strip()
                if marker in seen[name]:
                    issues.append(
                        validators.Issue(
                            name,
                            "DUPLICATE_VALUE",
                            validators.SEVERITY_ERROR,
                            f"{name} repeats a value already seen in this batch",
                            value,
                        )
                    )
                seen[name].add(marker)

            record.validation_status = validators.status_for(issues)
            if record.validation_status == "INVALID":
                rejected += 1
            for issue in issues:
                session.add(
                    ValidationIssue(
                        raw_record_id=record.id,
                        job_id=job.id,
                        field_name=issue.field_name,
                        error_code=issue.error_code,
                        severity=issue.severity,
                        message=issue.message,
                        original_value=issue.original_value,
                    )
                )
        processed += len(records)
        job.processed_records = processed
        job.rejected_records = rejected
        session.commit()

    job.status = "COMPLETED_WITH_ERRORS" if rejected else "COMPLETED"
    session.commit()

    return {
        "total_records": job.total_records,
        "processed_records": job.processed_records,
        "rejected_records": job.rejected_records,
        "status": job.status,
    }


def _dataset_of(session: Session, job: IngestionJob):
    from app.models import Dataset

    dataset = session.get(Dataset, job.dataset_id)
    if dataset is None:
        raise ServiceError("DATASET_NOT_FOUND", "no dataset with that id", 404)
    return dataset


def report(session: Session, job: IngestionJob) -> dict:
    issues = session.scalars(select(ValidationIssue).where(ValidationIssue.job_id == job.id)).all()
    by_severity: dict[str, int] = defaultdict(int)
    by_code: dict[str, int] = defaultdict(int)
    for issue in issues:
        by_severity[issue.severity] += 1
        by_code[issue.error_code] += 1

    statuses = session.scalars(
        select(RawRecord.validation_status).where(RawRecord.job_id == job.id)
    ).all()
    by_status: dict[str, int] = defaultdict(int)
    for status in statuses:
        by_status[status or "PENDING"] += 1

    return {
        "job_id": str(job.id),
        "status": job.status,
        "schema_version": job.schema_version,
        "total_records": job.total_records,
        "processed_records": job.processed_records,
        "rejected_records": job.rejected_records,
        "issues": {
            "total": len(issues),
            "by_severity": dict(by_severity),
            "by_code": dict(by_code),
        },
        "records": dict(by_status),
        "processing": processing_service.summary(session, job),
    }
