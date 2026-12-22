import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    actor_email: str
    action: str
    entity_type: str
    entity_id: str
    detail: dict[str, Any] | None = None
    created_at: datetime | None = None
