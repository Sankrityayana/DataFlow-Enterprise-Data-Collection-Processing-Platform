import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

Operation = Literal[
    "trim",
    "collapse_spaces",
    "case",
    "date_format",
    "value_map",
    "default_value",
    "type_convert",
    "dedupe",
]


class RuleCreate(BaseModel):
    rule_name: str = Field(min_length=1, max_length=120)
    field_name: str = Field(min_length=1, max_length=200)
    operation: Operation
    configuration: dict[str, Any] = Field(default_factory=dict)


class RuleUpdate(BaseModel):
    rule_name: str | None = Field(default=None, min_length=1, max_length=120)
    configuration: dict[str, Any] | None = None
    is_active: bool | None = None


class RuleResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    rule_name: str
    field_name: str
    operation: str
    configuration: dict[str, Any]
    is_active: bool
    sequence: int
