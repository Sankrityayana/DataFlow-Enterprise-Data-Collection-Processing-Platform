from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import IngestionJob, RawRecord


def chunked_records(session: Session, job: IngestionJob, batch_size: int | None):
    # A chunk at a time so a 10,000-row job does not sit in memory, and so progress can be
    # committed after each batch.
    statement = select(RawRecord).where(RawRecord.job_id == job.id).order_by(RawRecord.row_number)
    if not batch_size:
        yield list(session.scalars(statement).all())
        return
    offset = 0
    while True:
        rows = list(session.scalars(statement.limit(batch_size).offset(offset)).all())
        if not rows:
            return
        yield rows
        offset += batch_size
