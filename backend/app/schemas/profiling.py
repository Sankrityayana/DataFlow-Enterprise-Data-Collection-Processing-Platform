import uuid
from typing import Any

from pydantic import BaseModel


class RecordSummary(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    row_number: int
    record_reference: str
    validation_status: str | None
    payload: dict[str, Any]


class ProfileResponse(BaseModel):
    dataset_id: uuid.UUID
    job_id: uuid.UUID
    schema_version: int
    total_records: int
    complete_records: int
    records_with_missing: int
    duplicate_records: int
    invalid_records: int
    fields: list[dict[str, Any]]
