import uuid
from datetime import datetime

from pydantic import BaseModel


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
