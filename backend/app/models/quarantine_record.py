import uuid
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

QUARANTINE_STATUSES = (
    "PENDING_REVIEW",
    "UNDER_INVESTIGATION",
    "CORRECTED",
    "REJECTED",
    "REPROCESSED",
)


class QuarantineRecord(Base):
    __tablename__ = "quarantine_records"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING_REVIEW', 'UNDER_INVESTIGATION', 'CORRECTED', "
            "'REJECTED', 'REPROCESSED')",
            name="quarantine_status_allowed",
        ),
        # One row per record per job: a re-run replaces the row rather than stacking one.
        UniqueConstraint("job_id", "raw_record_id", name="quarantine_job_raw_record"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    raw_record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("raw_records.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), index=True
    )
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="PENDING_REVIEW", index=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
