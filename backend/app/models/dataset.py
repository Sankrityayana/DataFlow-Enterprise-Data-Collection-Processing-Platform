import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base

SOURCE_TYPES = ("CSV", "JSON", "API")
STATUSES = ("ACTIVE", "ARCHIVED")


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="owner_name"),
        CheckConstraint("source_type IN ('CSV', 'JSON', 'API')", name="source_type_allowed"),
        CheckConstraint("status IN ('ACTIVE', 'ARCHIVED')", name="status_allowed"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(10), default="CSV")
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")
    # An integer rather than a foreign key: a dataset and its first schema would otherwise
    # each need the other to exist first.
    current_schema_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
