"""The background worker: claims a queued ingestion job and processes it.

Run with: python -m app.worker
"""

import time

from sqlalchemy.orm import Session

from app.core.logging import configure, get_logger
from app.core.settings import get_settings
from app.database.session import get_session_factory
from app.models import IngestionJob
from app.services import pipeline, queue

logger = get_logger(__name__)
POLL_SECONDS = 2.0


def run_once(session: Session) -> IngestionJob | None:
    job = queue.claim(session)
    if job is None:
        return None

    logger.info("worker claimed job=%s dataset=%s", job.id, job.dataset_id)
    try:
        pipeline.run_job(session, job)
    except Exception as exc:
        # A failed job is recorded and left alone: its raw records are still there, and
        # the next poll must not retry it in a loop.
        session.rollback()
        queue.fail(session, job, f"processing failed: {exc}")
        logger.exception("worker failed job=%s", job.id)
        return job

    logger.info(
        "worker finished job=%s status=%s processed=%d rejected=%d",
        job.id,
        job.status,
        job.processed_records,
        job.rejected_records,
    )
    return job


def process_all(session: Session) -> int:
    """Runs until the queue is empty. Returns how many jobs it processed."""
    count = 0
    while run_once(session) is not None:
        count += 1
    return count


def run_forever(poll_seconds: float = POLL_SECONDS) -> None:
    session = get_session_factory()()
    try:
        while True:
            job = run_once(session)
            if job is None:
                time.sleep(poll_seconds)
    finally:
        # An abandoned session keeps its connection checked out with an open transaction,
        # which blocks DDL from any other connection.
        session.close()


def main() -> None:
    configure(get_settings().log_level)
    logger.info("worker started")
    run_forever()


if __name__ == "__main__":
    main()
