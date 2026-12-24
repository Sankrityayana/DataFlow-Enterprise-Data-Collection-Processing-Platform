from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user, require_roles
from app.core.envelope import success
from app.core.exceptions import ServiceError
from app.database.session import get_session
from app.models import Dataset, ProcessedRecord, RawRecord, User
from app.schemas.dataset import (
    DatasetCreate,
    DatasetResponse,
    DatasetUpdate,
    PermissionGrant,
    SchemaCreate,
    SchemaResponse,
)
from app.schemas.processing import ProcessedRecordResponse
from app.schemas.profiling import ProfileResponse, RecordSummary
from app.services import datasets as dataset_service
from app.services import profiling as profiling_service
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


@router.get("/{dataset_id}/profile")
def dataset_profile(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    profile = profiling_service.profile_dataset(session, dataset)
    return success(
        ProfileResponse(**profile).model_dump(mode="json"),
        "profiled the most recent ingestion",
    )


@router.get("/{dataset_id}/records")
def list_records(
    dataset_id: UUID,
    status: Literal["VALID", "WARNING", "INVALID"] | None = Query(default=None),
    job_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    conditions = [RawRecord.dataset_id == dataset.id]
    if status:
        conditions.append(RawRecord.validation_status == status)
    if job_id is not None:
        # The profile describes one job; without this the list silently spans every batch.
        conditions.append(RawRecord.job_id == job_id)

    total = session.scalar(select(func.count()).select_from(RawRecord).where(*conditions)) or 0
    rows = session.scalars(
        select(RawRecord)
        .where(*conditions)
        .order_by(RawRecord.created_at.desc(), RawRecord.row_number)
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        RecordSummary(
            id=row.id,
            job_id=row.job_id,
            row_number=row.row_number,
            record_reference=row.record_reference,
            validation_status=row.validation_status,
            payload=row.payload,
        ).model_dump(mode="json")
        for row in rows
    ]
    return success({"items": items, "total": total, "limit": limit, "offset": offset})


@router.get("/{dataset_id}/records/{record_id}")
def get_record(
    dataset_id: UUID,
    record_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    record = session.get(RawRecord, record_id)
    # Scoped to the dataset in the path: a record id alone must not reach another tenant.
    if record is None or record.dataset_id != dataset.id:
        raise ServiceError("RECORD_NOT_FOUND", "no record with that id in this dataset", 404)
    return success(
        RecordSummary(
            id=record.id,
            job_id=record.job_id,
            row_number=record.row_number,
            record_reference=record.record_reference,
            validation_status=record.validation_status,
            payload=record.payload,
        ).model_dump(mode="json")
    )


@router.get("/{dataset_id}/processed-records")
def list_processed_records(
    dataset_id: UUID,
    classification: Literal["VALID", "CORRECTED", "QUARANTINED", "REJECTED"] | None = Query(
        default=None
    ),
    job_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    conditions = [ProcessedRecord.dataset_id == dataset.id]
    if classification:
        conditions.append(ProcessedRecord.classification == classification)
    if job_id is not None:
        # Same reason as the raw record list: a dataset can hold more than one batch.
        conditions.append(ProcessedRecord.job_id == job_id)

    total = (
        session.scalar(select(func.count()).select_from(ProcessedRecord).where(*conditions)) or 0
    )
    rows = session.scalars(
        select(ProcessedRecord)
        .where(*conditions)
        .order_by(ProcessedRecord.created_at.desc(), ProcessedRecord.id)
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        ProcessedRecordResponse(
            id=row.id,
            raw_record_id=row.raw_record_id,
            job_id=row.job_id,
            classification=row.classification,
            reason=row.reason,
            processed_payload=row.processed_payload,
        ).model_dump(mode="json")
        for row in rows
    ]
    return success({"items": items, "total": total, "limit": limit, "offset": offset})
