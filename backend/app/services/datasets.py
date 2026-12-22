from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import Dataset, DatasetPermission, User

MAX_LIMIT = 100


def _visible_to(user: User):
    if user.role == "ADMIN":
        return None
    granted = select(DatasetPermission.dataset_id).where(DatasetPermission.user_id == user.id)
    return or_(Dataset.owner_id == user.id, Dataset.id.in_(granted))


def create(session: Session, owner: User, name: str, description: str, source_type: str) -> Dataset:
    dataset = Dataset(
        name=name,
        description=description,
        source_type=source_type,
        owner_id=owner.id,
        status="ACTIVE",
        current_schema_version=0,
    )
    session.add(dataset)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ServiceError(
            "DATASET_NAME_TAKEN", "you already have a dataset with that name", 409, "name"
        ) from exc
    session.refresh(dataset)
    return dataset


def list_for(
    session: Session,
    user: User,
    search: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Dataset], int]:
    limit = max(1, min(limit, MAX_LIMIT))
    conditions = []
    scope = _visible_to(user)
    if scope is not None:
        conditions.append(scope)
    if search:
        conditions.append(Dataset.name.ilike(f"%{search}%"))
    if status:
        conditions.append(Dataset.status == status)

    total = session.scalar(select(func.count()).select_from(Dataset).where(*conditions)) or 0
    rows = session.scalars(
        select(Dataset)
        .where(*conditions)
        .order_by(Dataset.created_at.desc(), Dataset.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def update(
    session: Session, dataset: Dataset, name: str | None, description: str | None
) -> Dataset:
    if name is not None:
        dataset.name = name
    if description is not None:
        dataset.description = description
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ServiceError(
            "DATASET_NAME_TAKEN", "you already have a dataset with that name", 409, "name"
        ) from exc
    session.refresh(dataset)
    return dataset


def archive(session: Session, dataset: Dataset) -> Dataset:
    dataset.status = "ARCHIVED"
    session.commit()
    session.refresh(dataset)
    return dataset


def grant(session: Session, dataset: Dataset, user_id, level: str) -> DatasetPermission:
    # Checked explicitly: SQLite does not enforce foreign keys, so a missing user would
    # otherwise be stored as an orphan row instead of a clear 404.
    if session.get(User, user_id) is None:
        raise ServiceError("USER_NOT_FOUND", "no user with that id", 404, "user_id")
    existing = session.scalar(
        select(DatasetPermission).where(
            DatasetPermission.dataset_id == dataset.id, DatasetPermission.user_id == user_id
        )
    )
    if existing is not None:
        existing.level = level
        session.commit()
        return existing
    permission = DatasetPermission(dataset_id=dataset.id, user_id=user_id, level=level)
    session.add(permission)
    session.commit()
    return permission


def revoke(session: Session, dataset: Dataset, user_id) -> None:
    existing = session.scalar(
        select(DatasetPermission).where(
            DatasetPermission.dataset_id == dataset.id, DatasetPermission.user_id == user_id
        )
    )
    if existing is None:
        raise ServiceError("PERMISSION_NOT_FOUND", "that user has no permission here", 404)
    session.delete(existing)
    session.commit()
