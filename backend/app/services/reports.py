from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Dataset,
    IngestionJob,
    ProcessedRecord,
    QuarantineRecord,
    RawRecord,
    User,
    ValidationIssue,
)
from app.services import schemas as schema_service
from app.services.access import visible_dataset_ids
from app.services.profiling import _latest_job

DUPLICATE_PREFIX = "duplicates an earlier record"
DONE_STATUSES = ("COMPLETED", "COMPLETED_WITH_ERRORS")


def _metric(numerator: int, denominator: int) -> dict:
    # 0 of 0 is neither perfect nor bad, so the percentage is null rather than zero.
    percent = round(numerator / denominator * 100, 2) if denominator else None
    return {"numerator": numerator, "denominator": denominator, "percent": percent}


def quality_report(session: Session, dataset: Dataset) -> dict:
    job = _latest_job(session, dataset)
    if job is None:
        from app.core.exceptions import ServiceError

        raise ServiceError(
            "NO_INGESTION", "this dataset has no completed ingestion to report on", 409
        )

    schema = schema_service.get_version(session, dataset, job.schema_version)
    required = [
        field["name"] for field in schema.definition.get("fields", []) if field.get("required")
    ]

    processed = list(
        session.scalars(select(ProcessedRecord).where(ProcessedRecord.job_id == job.id)).all()
    )
    raw = list(session.scalars(select(RawRecord).where(RawRecord.job_id == job.id)).all())

    def blank(value) -> bool:
        return value is None or (isinstance(value, str) and not value.strip())

    filled = sum(
        1
        for record in processed
        for name in required
        if not blank(record.processed_payload.get(name))
    )
    by_class = defaultdict(int)
    for record in processed:
        by_class[record.classification] += 1
    duplicates = sum(1 for record in processed if record.reason.startswith(DUPLICATE_PREFIX))
    evaluated = len(raw)
    passing_initial = sum(1 for record in raw if record.validation_status != "INVALID")

    issues = list(session.scalars(select(ValidationIssue).where(ValidationIssue.job_id == job.id)))
    by_code: dict[str, int] = defaultdict(int)
    by_severity: dict[str, int] = defaultdict(int)
    for issue in issues:
        by_code[issue.error_code] += 1
        by_severity[issue.severity] += 1

    return {
        "dataset_id": str(dataset.id),
        "dataset_name": dataset.name,
        "job_id": str(job.id),
        "schema_version": job.schema_version,
        "generated_at": datetime.now(UTC).isoformat(),
        "records": {
            "total": job.total_records,
            "evaluated": evaluated,
            "valid": by_class["VALID"],
            "corrected": by_class["CORRECTED"],
            "quarantined": by_class["QUARANTINED"],
            "rejected": by_class["REJECTED"],
        },
        "metrics": {
            # Required fields only: a missing optional value is not a completeness fault.
            "completeness": _metric(filled, len(processed) * len(required)),
            "validity_initial": _metric(passing_initial, evaluated),
            "validity_post_cleaning": _metric(
                by_class["VALID"] + by_class["CORRECTED"], len(processed)
            ),
            "duplicate_rate": _metric(duplicates, len(processed)),
            "correction_rate": _metric(by_class["CORRECTED"], len(processed)),
        },
        "issues": {
            "total": len(issues),
            "by_severity": dict(by_severity),
            "by_code": dict(by_code),
        },
    }


def dashboard(session: Session, user: User) -> dict:
    dataset_ids = visible_dataset_ids(session, user)
    datasets = list(session.scalars(select(Dataset).where(Dataset.id.in_(dataset_ids))).all())
    jobs = list(
        session.scalars(
            select(IngestionJob)
            .where(IngestionJob.dataset_id.in_(dataset_ids))
            .order_by(IngestionJob.created_at.desc(), IngestionJob.id)
        ).all()
    )
    processed = list(
        session.scalars(
            select(ProcessedRecord).where(ProcessedRecord.dataset_id.in_(dataset_ids))
        ).all()
    )
    quarantine_open = sum(
        1
        for row in session.scalars(
            select(QuarantineRecord).where(
                QuarantineRecord.job_id.in_([job.id for job in jobs] or [None])
            )
        ).all()
        if row.status in ("PENDING_REVIEW", "UNDER_INVESTIGATION")
    )

    by_class = defaultdict(int)
    for record in processed:
        by_class[record.classification] += 1
    duplicates = sum(1 for record in processed if record.reason.startswith(DUPLICATE_PREFIX))
    failed = sum(1 for job in jobs if job.status == "FAILED")

    recent = []
    for job in jobs[:10]:
        duration = None
        if job.started_at and job.completed_at:
            duration = round((job.completed_at - job.started_at).total_seconds(), 3)
        recent.append(
            {
                "id": str(job.id),
                "dataset_id": str(job.dataset_id),
                "status": job.status,
                "total_records": job.total_records,
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "duration_seconds": duration,
            }
        )

    return {
        "overview": {
            "datasets": len(datasets),
            "jobs": len(jobs),
            "processed_records": len(processed),
            "quarantined_records": by_class["QUARANTINED"],
            "rejected_records": by_class["REJECTED"],
            "open_quarantine": quarantine_open,
        },
        "quality": {
            "validity_post_cleaning": _metric(
                by_class["VALID"] + by_class["CORRECTED"], len(processed)
            ),
            "duplicate_rate": _metric(duplicates, len(processed)),
            "correction_rate": _metric(by_class["CORRECTED"], len(processed)),
        },
        "activity": {
            "recent_jobs": recent,
            "failure_rate": _metric(failed, len(jobs)),
        },
        "datasets": [
            {
                "id": str(dataset.id),
                "name": dataset.name,
                "status": dataset.status,
                "processed_records": sum(
                    1 for record in processed if record.dataset_id == dataset.id
                ),
                "quarantined_records": sum(
                    1
                    for record in processed
                    if record.dataset_id == dataset.id and record.classification == "QUARANTINED"
                ),
            }
            for dataset in datasets
        ],
    }
