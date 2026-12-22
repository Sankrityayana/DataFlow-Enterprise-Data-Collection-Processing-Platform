import uuid

from pydantic import BaseModel


class IssueResponse(BaseModel):
    id: uuid.UUID
    raw_record_id: uuid.UUID
    field_name: str
    error_code: str
    severity: str
    message: str
    original_value: object | None = None
