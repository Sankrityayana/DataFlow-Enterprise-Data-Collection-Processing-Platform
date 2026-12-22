import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class RawRecord(Base):
    __tablename__ = "raw_records"
    __table_args__ = (UniqueConstraint("job_id", "row_number", name="job_row"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    record_reference: Mapped[str] = mapped_column(String(200), default="")
    # The original payload, written before any validation and never modified afterwards.
    payload: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    row_number: Mapped[int] = mapped_column()
    # Set by the validation pass: VALID, WARNING or INVALID. Null means not yet validated.
    validation_status: Mapped[str | None] = mapped_column(String(10), default=None, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
