from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.envelope import success
from app.database.session import get_session
from app.models import User
from app.schemas.audit import AuditLogResponse
from app.services import audit as audit_service

router = APIRouter(prefix="/audit-logs", tags=["audit"])

MAX_LIMIT = 100


@router.get("")
def list_audit_logs(
    entity_type: str | None = Query(default=None, max_length=40),
    entity_id: str | None = Query(default=None, max_length=64),
    action: Literal[
        "dataset.create",
        "dataset.update",
        "dataset.archive",
        "dataset.permission.grant",
        "dataset.permission.revoke",
        "schema.create",
        "ingestion.submit",
        "auth.register",
        "auth.login",
        "auth.login_failed",
        "auth.logout",
        "auth.refresh",
    ]
    | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    # Admin only: the trail spans every tenant, so a non-admin would read other people's activity.
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    rows, total = audit_service.list_entries(session, entity_type, entity_id, action, limit, offset)
    items = [
        AuditLogResponse(
            id=row.id,
            actor_id=row.actor_id,
            actor_email=row.actor_email,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            detail=row.detail,
            created_at=row.created_at,
        ).model_dump(mode="json")
        for row in rows
    ]
    return success({"items": items, "total": total, "limit": limit, "offset": offset})
