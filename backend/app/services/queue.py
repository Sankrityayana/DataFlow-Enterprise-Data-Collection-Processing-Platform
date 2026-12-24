from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import IngestionJob

QUEUED = "QUEUED"
PROCESSING = "PROCESSING"


def enqueue(session: Session, job: IngestionJob) -> IngestionJob:
    job.status = QUEUED
    job.error_message = ""
    job.started_at = None
    job.completed_at = None
    session.commit()
    session.refresh(job)
    return job


def claim(session: Session) -> IngestionJob | None:
    # FOR UPDATE SKIP LOCKED: two workers polling at once must not take the same job.
    # SQLite ignores the lock, which is fine because the tests run one worker.
    job = session.scalar(
        select(IngestionJob)
        .where(IngestionJob.status == QUEUED)
        .order_by(IngestionJob.created_at, IngestionJob.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = PROCESSING
    job.started_at = datetime.now(UTC)
    session.commit()
    return job


def fail(session: Session, job: IngestionJob, message: str) -> IngestionJob:
    job.status = "FAILED"
    job.error_message = message[:1000]
    job.completed_at = datetime.now(UTC)
    session.commit()
    return job
