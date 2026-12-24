import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CorrectionRequest(BaseModel):
    payload: dict[str, Any] = Field(min_length=1)


class QuarantineResponse(BaseModel):
    id: uuid.UUID
    raw_record_id: uuid.UUID
    job_id: uuid.UUID
    dataset_id: uuid.UUID
    record_reference: str
    reason: str
    status: str
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    created_at: datetime | None = None
