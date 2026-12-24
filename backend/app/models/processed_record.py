import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

CLASSIFICATIONS = ("VALID", "CORRECTED", "QUARANTINED", "REJECTED")


class ProcessedRecord(Base):
    __tablename__ = "processed_records"
    __table_args__ = (
        CheckConstraint(
            "classification IN ('VALID', 'CORRECTED', 'QUARANTINED', 'REJECTED')",
            name="classification_allowed",
        ),
        # One processed row per raw record per job: a concurrent re-run would otherwise
        # leave the same record classified twice.
        UniqueConstraint("job_id", "raw_record_id", name="job_raw_record"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    raw_record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("raw_records.id", ondelete="CASCADE"), index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), index=True
    )
    processed_payload: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    classification: Mapped[str] = mapped_column(String(12), index=True)
    # Why this record is not simply valid: a duplicate, for instance. Empty when none.
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
