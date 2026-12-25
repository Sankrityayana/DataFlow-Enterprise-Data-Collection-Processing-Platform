import uuid
from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

EXPORT_FORMATS = ("CSV", "JSON")
EXPORT_CLASSIFICATIONS = ("VALID", "CORRECTED", "QUARANTINED", "REJECTED")


class Export(Base):
    __tablename__ = "exports"
    __table_args__ = (
        CheckConstraint("format IN ('CSV', 'JSON')", name="export_format_allowed"),
        CheckConstraint(
            "classification IN ('', 'VALID', 'CORRECTED', 'QUARANTINED', 'REJECTED')",
            name="export_classification_allowed",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    format: Mapped[str] = mapped_column(String(8))
    # Empty means every classification; the spec's four export kinds are the other values.
    classification: Mapped[str] = mapped_column(String(12), default="")
    status: Mapped[str] = mapped_column(String(20), default="COMPLETED")
    storage_reference: Mapped[str] = mapped_column(String(300), default="")
    # The spec asks for the schema version in the export metadata; a CSV header cannot carry it.
    schema_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
