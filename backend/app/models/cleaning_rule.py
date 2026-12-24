import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

CLEANING_OPERATIONS = (
    "trim",
    "collapse_spaces",
    "case",
    "date_format",
    "value_map",
    "default_value",
    "type_convert",
    "dedupe",
)


class CleaningRule(Base):
    __tablename__ = "cleaning_rules"
    __table_args__ = (
        CheckConstraint(
            "operation IN ('trim', 'collapse_spaces', 'case', 'date_format', 'value_map', "
            "'default_value', 'type_convert', 'dedupe')",
            name="operation_allowed",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    rule_name: Mapped[str] = mapped_column(String(120))
    field_name: Mapped[str] = mapped_column(String(200))
    operation: Mapped[str] = mapped_column(String(30))
    configuration: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), default=dict
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Position in the run order. created_at cannot serve: both Postgres and SQLite give
    # every row in one transaction the same timestamp.
    sequence: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
