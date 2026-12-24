from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import Dataset, IngestionJob, RawRecord
from app.processors import profiler
from app.services import schemas as schema_service

PROFILED_STATUSES = ("COMPLETED", "COMPLETED_WITH_ERRORS")


def _latest_job(session: Session, dataset: Dataset) -> IngestionJob | None:
    return session.scalar(
        select(IngestionJob)
        .where(
            IngestionJob.dataset_id == dataset.id,
            IngestionJob.status.in_(PROFILED_STATUSES),
        )
        .order_by(IngestionJob.created_at.desc(), IngestionJob.id)
        .limit(1)
    )


def profile_dataset(session: Session, dataset: Dataset) -> dict:
    job = _latest_job(session, dataset)
    if job is None:
        raise ServiceError(
            "NO_INGESTION", "this dataset has no completed ingestion to profile", 409
        )

    schema = schema_service.get_version(session, dataset, job.schema_version)
    records = session.scalars(
        select(RawRecord).where(RawRecord.job_id == job.id).order_by(RawRecord.row_number)
    ).all()

    profile = profiler.profile_rows(
        [record.payload for record in records], schema.definition.get("fields", [])
    )
    profile["dataset_id"] = str(dataset.id)
    profile["job_id"] = str(job.id)
    profile["schema_version"] = job.schema_version
    # Straight from validation, so the profile cannot disagree with the issue list.
    profile["invalid_records"] = sum(
        1 for record in records if record.validation_status == "INVALID"
    )
    return profile
