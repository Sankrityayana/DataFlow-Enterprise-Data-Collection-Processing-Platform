import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class TransformationLog(Base):
    __tablename__ = "transformation_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    raw_record_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("raw_records.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), index=True
    )
    field_name: Mapped[str] = mapped_column(String(200))
    original_value: Mapped[object | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    corrected_value: Mapped[object | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    # Kept when the rule is deleted: the change happened, whatever became of the rule.
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cleaning_rules.id", ondelete="SET NULL"), default=None, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
