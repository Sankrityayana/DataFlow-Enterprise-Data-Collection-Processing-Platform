from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user, require_roles
from app.core.envelope import success
from app.database.session import get_session
from app.models import User
from app.schemas.quarantine import CorrectionRequest
from app.services import quarantine as quarantine_service

router = APIRouter(tags=["quarantine"], dependencies=[Depends(csrf_protect)])

Status = Literal["PENDING_REVIEW", "UNDER_INVESTIGATION", "CORRECTED", "REJECTED", "REPROCESSED"]
MAX_LIMIT = 100


def _present(row, record) -> dict:
    return {
        "id": str(row.id),
        "raw_record_id": str(row.raw_record_id),
        "job_id": str(row.job_id),
        "dataset_id": str(record.dataset_id),
        "record_reference": record.record_reference,
        "reason": row.reason,
        "status": row.status,
        "reviewed_by": str(row.reviewed_by) if row.reviewed_by else None,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _serialise(detail: dict) -> dict:
    return {
        **detail,
        "id": str(detail["id"]),
        "raw_record_id": str(detail["raw_record_id"]),
        "job_id": str(detail["job_id"]),
        "dataset_id": str(detail["dataset_id"]),
        "reviewed_by": str(detail["reviewed_by"]) if detail["reviewed_by"] else None,
        "reviewed_at": detail["reviewed_at"].isoformat() if detail["reviewed_at"] else None,
        "created_at": detail["created_at"].isoformat() if detail["created_at"] else None,
    }


@router.get("/quarantine")
def list_quarantine(
    status: Status | None = Query(default=None),
    dataset_id: UUID | None = Query(default=None),
    job_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    rows, total = quarantine_service.list_records(
        session,
        user,
        status=status,
        dataset_id=dataset_id,
        job_id=job_id,
        limit=limit,
        offset=offset,
    )
    return success(
        {
            "items": [_present(row, record) for row, record in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }
    )


@router.get("/quarantine/{quarantine_id}")
def get_quarantine(
    quarantine_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    detail = quarantine_service.detail(session, user, quarantine_id)
    detail = _serialise(detail)
    detail["issues"] = [
        {
            "field_name": issue.field_name,
            "error_code": issue.error_code,
            "severity": issue.severity,
            "message": issue.message,
            "original_value": issue.original_value,
        }
        for issue in quarantine_service.issues_for(session, quarantine_id)
    ]
    return success(detail)


@router.post("/quarantine/{quarantine_id}/correct")
def correct_quarantine(
    quarantine_id: UUID,
    body: CorrectionRequest,
    user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    session: Session = Depends(get_session),
) -> dict:
    detail = quarantine_service.correct(session, user, quarantine_id, body.payload)
    return success(_serialise(detail), "record corrected")


@router.post("/quarantine/{quarantine_id}/retry")
def retry_quarantine(
    quarantine_id: UUID,
    user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    session: Session = Depends(get_session),
) -> dict:
    detail = quarantine_service.retry(session, user, quarantine_id)
    return success(_serialise(detail), "record reprocessed")


@router.post("/quarantine/{quarantine_id}/reject")
def reject_quarantine(
    quarantine_id: UUID,
    user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    session: Session = Depends(get_session),
) -> dict:
    detail = quarantine_service.reject(session, user, quarantine_id)
    return success(_serialise(detail), "record rejected")
