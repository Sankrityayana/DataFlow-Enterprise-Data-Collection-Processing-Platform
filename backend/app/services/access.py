from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import Dataset, DatasetPermission, User

# Ordered from least to most access, so a level comparison is an index comparison.
LEVELS = ("VIEW", "MANAGE")


def _rank(level: str) -> int:
    return LEVELS.index(level)


def permission_for(session: Session, user: User, dataset: Dataset) -> str | None:
    if user.role == "ADMIN":
        return "MANAGE"
    if dataset.owner_id == user.id:
        return "MANAGE"
    row = session.scalar(
        select(DatasetPermission).where(
            DatasetPermission.dataset_id == dataset.id,
            DatasetPermission.user_id == user.id,
        )
    )
    return row.level if row is not None else None


def dataset_access(session: Session, user: User, dataset_id, level: str = "VIEW") -> Dataset:
    dataset = session.get(Dataset, dataset_id)
    # 404 for missing and for forbidden alike: confirming a dataset exists is itself a leak.
    if dataset is None:
        raise ServiceError("DATASET_NOT_FOUND", "no dataset with that id", 404)
    granted = permission_for(session, user, dataset)
    if granted is None or _rank(granted) < _rank(level):
        raise ServiceError("DATASET_NOT_FOUND", "no dataset with that id", 404)
    return dataset


def visible_dataset_ids(session: Session, user: User) -> list:
    # The one place that answers "which datasets may this user see". Every list endpoint
    # calls it, so a filter cannot be forgotten in one of them and left in another.
    if user.role == "ADMIN":
        return list(session.scalars(select(Dataset.id)).all())
    owned = session.scalars(select(Dataset.id).where(Dataset.owner_id == user.id)).all()
    granted = session.scalars(
        select(DatasetPermission.dataset_id).where(DatasetPermission.user_id == user.id)
    ).all()
    return list({*owned, *granted})
