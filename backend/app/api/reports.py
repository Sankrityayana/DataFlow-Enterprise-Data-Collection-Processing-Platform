from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user
from app.core.envelope import success
from app.database.session import get_session
from app.models import User
from app.services import reports as report_service
from app.services.access import dataset_access

router = APIRouter(tags=["reports"], dependencies=[Depends(csrf_protect)])


@router.get("/datasets/{dataset_id}/quality-report")
def dataset_quality_report(
    dataset_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id)
    return success(report_service.quality_report(session, dataset))


@router.get("/dashboard")
def dashboard(
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    return success(report_service.dashboard(session, user))
