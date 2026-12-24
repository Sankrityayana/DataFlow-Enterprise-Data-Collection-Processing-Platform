from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.settings import get_settings
from app.models import IngestionJob
from app.services import processing as processing_service
from app.services import validation as validation_service


def run_job(session: Session, job: IngestionJob, batch_size: int | None = None) -> dict:
    batch = batch_size or get_settings().batch_size

    validation_service.validate_job(session, job, batch)
    summary = processing_service.process_job(session, job, batch)

    # Cleaning can quarantine or reject what validation passed, so the final status is
    # decided after both passes, not by validation alone.
    has_problems = job.rejected_records > 0 or summary["quarantined"] > 0 or summary["rejected"] > 0
    job.status = "COMPLETED_WITH_ERRORS" if has_problems else "COMPLETED"
    job.completed_at = datetime.now(UTC)
    session.commit()
    return summary
