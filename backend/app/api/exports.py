from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import csrf_protect, current_user, require_roles
from app.core.envelope import success
from app.core.storage import get_storage
from app.database.session import get_session
from app.models import Export, User
from app.schemas.export import ExportRequest
from app.services import exports as export_service
from app.services.access import dataset_access

router = APIRouter(tags=["exports"], dependencies=[Depends(csrf_protect)])
MAX_LIMIT = 100
MEDIA_TYPES = {"CSV": "text/csv", "JSON": "application/json"}


def _present(export: Export) -> dict:
    return {
        "id": str(export.id),
        "dataset_id": str(export.dataset_id),
        "requested_by": str(export.requested_by) if export.requested_by else None,
        "format": export.format,
        "classification": export.classification,
        "status": export.status,
        "schema_version": export.schema_version,
        "created_at": export.created_at.isoformat() if export.created_at else None,
    }


@router.post("/datasets/{dataset_id}/exports", status_code=201)
def create_export(
    dataset_id: UUID,
    body: ExportRequest,
    user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    session: Session = Depends(get_session),
) -> dict:
    dataset = dataset_access(session, user, dataset_id, "MANAGE")
    export = export_service.create(
        session, user, dataset, body.format, body.classification, get_storage()
    )
    return success(_present(export), "export ready")


@router.get("/exports")
def list_exports(
    dataset_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    rows, total = export_service.list_exports(
        session, user, dataset_id=dataset_id, limit=limit, offset=offset
    )
    return success(
        {"items": [_present(row) for row in rows], "total": total, "limit": limit, "offset": offset}
    )


@router.get("/exports/{export_id}")
def get_export(
    export_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    return success(_present(export_service.get(session, user, export_id)))


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: UUID,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> Response:
    export, content = export_service.download(session, user, export_id, get_storage())
    filename = f"export-{export.id}.{export.format.lower()}"
    return Response(
        content=content,
        media_type=MEDIA_TYPES[export.format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
