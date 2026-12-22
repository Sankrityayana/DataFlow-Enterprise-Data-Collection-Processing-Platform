from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, User

MAX_DETAIL_CHARS = 4000


def record(
    session: Session,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: str = "",
    detail: dict | None = None,
) -> AuditLog:
    # Added to the caller's transaction, never committed here: an action that rolls back
    # must not leave an audit row claiming it happened.
    entry = AuditLog(
        actor_id=actor.id if actor is not None else None,
        actor_email=actor.email if actor is not None else "",
        action=action,
        entity_type=entity_type,
        entity_id="" if entity_id is None else str(entity_id)[:64],
        detail=detail,
    )
    session.add(entry)
    return entry


def list_entries(
    session: Session,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    from sqlalchemy import func

    conditions = []
    if entity_type:
        conditions.append(AuditLog.entity_type == entity_type)
    if entity_id:
        conditions.append(AuditLog.entity_id == str(entity_id))
    if action:
        conditions.append(AuditLog.action == action)

    total = session.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = session.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total
