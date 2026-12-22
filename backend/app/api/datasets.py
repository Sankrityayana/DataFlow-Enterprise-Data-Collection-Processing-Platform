from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user, require_roles
from app.core.envelope import success
from app.database.session import get_session
from app.models import Dataset, User
from app.schemas.dataset import (
    DatasetCreate,
    DatasetResponse,
    DatasetUpdate,
    PermissionGrant,
    SchemaCreate,
    SchemaResponse,
)
from app.services import datasets as dataset_service
from app.services import schemas as schema_service
from app.services.access import dataset_access

# Every write on this router is CSRF-checked; the dependency skips safe methods itself.
router = APIRouter(prefix="/datasets", tags=["datasets"], dependencies=[Depends(csrf_protect)])


def _present(dataset: Dataset) -> dict:
    return DatasetResponse(
        id=dataset.id,
        name=dataset.name,
        description=dataset.description,
        source_type=dataset.source_type,
        status=dataset.status,
        current_schema_version=dataset.current_schema_version,
    ).model_dump(mode="json")


def _present_schema(schema) -> dict:
    return SchemaResponse(
        id=schema.id, version=schema.version, definition=schema.definition
    ).model_dump(mode="json")


@router.post("", status_code=201)
def create_dataset(
    payload: DatasetCreate,
    user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_service.create(
        session, user, payload.name, payload.description, payload.source_type
    )
    return success(_present(dataset), "dataset created")


@router.get("")
def list_datasets(
    search: str | None = Query(default=None, max_length=120),
    status: Literal["ACTIVE", "ARCHIVED"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    rows, total = dataset_service.list_for(session, user, search, status, limit, offset)
    return success(
        {
            "items": [_present(row) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@router.get("/{dataset_id}")
def get_dataset(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    return success(_present(dataset_access(session, user, dataset_id)))


@router.patch("/{dataset_id}")
def update_dataset(
    dataset_id: UUID,
    payload: DatasetUpdate,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    updated = dataset_service.update(session, dataset, payload.name, payload.description, user)
    return success(_present(updated), "dataset updated")


@router.post("/{dataset_id}/archive")
def archive_dataset(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    archived = dataset_service.archive(session, dataset, user)
    return success(_present(archived), "dataset archived")


@router.post("/{dataset_id}/schemas", status_code=201)
def create_schema(
    dataset_id: UUID,
    payload: SchemaCreate,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    schema = schema_service.create_version(session, dataset, user, payload.definition)
    return success(_present_schema(schema), "schema version created")


@router.get("/{dataset_id}/schemas")
def list_schemas(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    rows = schema_service.list_versions(session, dataset)
    return success({"items": [_present_schema(row) for row in rows]})


@router.get("/{dataset_id}/schemas/{version}")
def get_schema(
    dataset_id: UUID,
    version: int,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    return success(_present_schema(schema_service.get_version(session, dataset, version)))


@router.post("/{dataset_id}/permissions", status_code=201)
def grant_permission(
    dataset_id: UUID,
    payload: PermissionGrant,
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    permission = dataset_service.grant(session, dataset, payload.user_id, payload.level, user)
    return success({"user_id": str(permission.user_id), "level": permission.level}, "granted")


@router.delete("/{dataset_id}/permissions/{user_id}")
def revoke_permission(
    dataset_id: UUID,
    user_id: UUID,
    user: User = Depends(require_roles("ADMIN")),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    dataset_service.revoke(session, dataset, user_id, user)
    return success(None, "revoked")
