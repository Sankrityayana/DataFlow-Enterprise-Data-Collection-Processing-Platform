import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

SourceType = Literal["CSV", "JSON", "API"]
PermissionLevel = Literal["VIEW", "MANAGE"]


class DatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    source_type: SourceType = "CSV"


class DatasetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)


class DatasetResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    source_type: str
    status: str
    current_schema_version: int


class SchemaCreate(BaseModel):
    definition: dict[str, Any]


class SchemaResponse(BaseModel):
    id: uuid.UUID
    version: int
    definition: dict[str, Any]


class PermissionGrant(BaseModel):
    user_id: uuid.UUID
    level: PermissionLevel
