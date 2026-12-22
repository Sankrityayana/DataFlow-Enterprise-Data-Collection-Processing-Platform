import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class JobResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    source_type: str
    source_reference: str
    status: str
    total_records: int
    processed_records: int
    rejected_records: int
    error_message: str
    created_at: datetime | None = None


class RecordsRequest(BaseModel):
    source: str = Field(default="external_application", max_length=300)
    records: list[dict[str, Any]]
