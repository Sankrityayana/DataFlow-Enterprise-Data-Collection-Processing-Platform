import uuid

from pydantic import BaseModel


class ProcessResponse(BaseModel):
    job_id: uuid.UUID
    total_records: int
    valid: int
    corrected: int
    quarantined: int
    rejected: int
    dropped: int
    transformations: int


class ProcessedRecordResponse(BaseModel):
    id: uuid.UUID
    raw_record_id: uuid.UUID
    job_id: uuid.UUID
    classification: str
    reason: str
    processed_payload: dict


class TransformationResponse(BaseModel):
    id: uuid.UUID
    raw_record_id: uuid.UUID
    field_name: str
    original_value: object | None = None
    corrected_value: object | None = None
    rule_id: uuid.UUID | None = None
