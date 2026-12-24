from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user
from app.core.envelope import success
from app.core.exceptions import ServiceError
from app.core.settings import get_settings
from app.core.storage import get_storage
from app.database.session import get_session
from app.models import (
    Dataset,
    IngestionJob,
    TransformationLog,
    User,
    ValidationIssue,
)
from app.schemas.ingestion import JobResponse, RecordsRequest
from app.schemas.processing import TransformationResponse
from app.schemas.validation import IssueResponse
from app.services import ingestion as ingestion_service
from app.services import queue
from app.services import validation as validation_service
from app.services.access import dataset_access, visible_dataset_ids

router = APIRouter(tags=["ingestions"], dependencies=[Depends(csrf_protect)])

MAX_LIMIT = 100


def _present(job: IngestionJob) -> dict:
    return JobResponse(
        id=job.id,
        dataset_id=job.dataset_id,
        source_type=job.source_type,
        source_reference=job.source_reference,
        status=job.status,
        total_records=job.total_records,
        processed_records=job.processed_records,
        rejected_records=job.rejected_records,
        error_message=job.error_message,
        created_at=job.created_at,
    ).model_dump(mode="json")


@router.post("/datasets/{dataset_id}/ingestions/upload", status_code=201)
def upload_file(
    dataset_id: UUID,
    file: UploadFile = File(...),
    x_idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    # Bounded read: a multi-gigabyte upload must not land in memory before it is refused.
    content = file.file.read(get_settings().upload_max_bytes + 1)
    job, replayed = ingestion_service.submit_upload(
        session,
        user,
        dataset,
        file.filename or "upload.csv",
        content,
        get_storage(),
        x_idempotency_key,
    )
    return success(_present(job), "already ingested" if replayed else "ingestion accepted")


@router.post("/datasets/{dataset_id}/ingestions/records", status_code=201)
def ingest_records(
    dataset_id: UUID,
    payload: RecordsRequest,
    x_idempotency_key: str | None = Header(default=None),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    job, replayed = ingestion_service.submit_records(
        session,
        user,
        dataset,
        payload.records,
        payload.source,
        get_storage(),
        x_idempotency_key,
    )
    return success(_present(job), "already ingested" if replayed else "records accepted")


@router.get("/ingestions")
def list_ingestions(
    dataset_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    if dataset_id is not None:
        dataset_access(session, user, dataset_id)
        visible = [dataset_id]
    else:
        visible = visible_dataset_ids(session, user)

    rows, total = ingestion_service.list_jobs(session, visible, limit, offset)
    return success(
        {"items": [_present(row) for row in rows], "total": total, "limit": limit, "offset": offset}
    )


@router.get("/ingestions/{job_id}")
def get_ingestion(
    job_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ServiceError("JOB_NOT_FOUND", "no ingestion job with that id", 404)
    dataset_access(session, user, job.dataset_id)
    return success(_present(job))


def _accessible_job(session: Session, user: User, job_id, level: str = "VIEW") -> IngestionJob:
    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ServiceError("JOB_NOT_FOUND", "no ingestion job with that id", 404)
    dataset_access(session, user, job.dataset_id, level)
    return job


@router.get("/ingestions/{job_id}/issues")
def list_issues(
    job_id: UUID,
    severity: Literal["ERROR", "WARNING"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = _accessible_job(session, user, job_id)
    conditions = [ValidationIssue.job_id == job.id]
    if severity:
        conditions.append(ValidationIssue.severity == severity)

    total = (
        session.scalar(select(func.count()).select_from(ValidationIssue).where(*conditions)) or 0
    )
    rows = session.scalars(
        select(ValidationIssue)
        .where(*conditions)
        .order_by(ValidationIssue.raw_record_id, ValidationIssue.error_code)
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        IssueResponse(
            id=row.id,
            raw_record_id=row.raw_record_id,
            field_name=row.field_name,
            error_code=row.error_code,
            severity=row.severity,
            message=row.message,
            original_value=row.original_value,
        ).model_dump(mode="json")
        for row in rows
    ]
    return success({"items": items, "total": total, "limit": limit, "offset": offset})


@router.get("/ingestions/{job_id}/report")
def job_report(
    job_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = _accessible_job(session, user, job_id)
    return success(validation_service.report(session, job))


@router.post("/ingestions/{job_id}/process", status_code=202)
def process_ingestion(
    job_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = _accessible_job(session, user, job_id, "MANAGE")
    dataset = session.get(Dataset, job.dataset_id)
    if dataset is not None and dataset.status == "ARCHIVED":
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    if job.status == "PROCESSING":
        raise ServiceError("JOB_RUNNING", "this job is already being processed", 409)
    queued = queue.enqueue(session, job)
    return success(_present(queued), "job queued")


@router.get("/ingestions/{job_id}/progress")
def job_progress(
    job_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = _accessible_job(session, user, job_id)
    total = job.total_records or 0
    processed = job.processed_records or 0
    return success(
        {
            "job_id": str(job.id),
            "status": job.status,
            "total_records": total,
            "processed_records": processed,
            "percent": round(processed / total * 100, 2) if total else 0.0,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        }
    )


@router.get("/ingestions/{job_id}/transformations")
def list_transformations(
    job_id: UUID,
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    job = _accessible_job(session, user, job_id)
    conditions = [TransformationLog.job_id == job.id]
    total = (
        session.scalar(select(func.count()).select_from(TransformationLog).where(*conditions)) or 0
    )
    rows = session.scalars(
        select(TransformationLog)
        .where(*conditions)
        .order_by(TransformationLog.created_at, TransformationLog.id)
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        TransformationResponse(
            id=row.id,
            raw_record_id=row.raw_record_id,
            field_name=row.field_name,
            original_value=row.original_value,
            corrected_value=row.corrected_value,
            rule_id=row.rule_id,
        ).model_dump(mode="json")
        for row in rows
    ]
    return success({"items": items, "total": total, "limit": limit, "offset": offset})
