import uuid
from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

SEVERITIES = ("ERROR", "WARNING")


class ValidationIssue(Base):
    __tablename__ = "validation_issues"
    __table_args__ = (CheckConstraint("severity IN ('ERROR', 'WARNING')", name="severity_allowed"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    raw_record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("raw_records.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), index=True
    )
    field_name: Mapped[str] = mapped_column(String(200), default="")
    error_code: Mapped[str] = mapped_column(String(50), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text, default="")
    original_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
