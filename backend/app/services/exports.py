from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.core.storage import Storage
from app.models import Dataset, Export, ProcessedRecord, User
from app.processors import exporter
from app.services import audit as audit_service
from app.services import schemas as schema_service
from app.services.access import dataset_access, visible_dataset_ids

EXTENSIONS = {"CSV": "csv", "JSON": "json"}


def create(
    session: Session,
    user: User,
    dataset: Dataset,
    export_format: str,
    classification: str,
    storage: Storage,
) -> Export:
    statement = select(ProcessedRecord).where(ProcessedRecord.dataset_id == dataset.id)
    if classification:
        statement = statement.where(ProcessedRecord.classification == classification)
    rows = [
        record.processed_payload
        for record in session.scalars(
            statement.order_by(ProcessedRecord.created_at, ProcessedRecord.id)
        ).all()
    ]
    if not rows:
        raise ServiceError(
            "NOTHING_TO_EXPORT", "this dataset has no processed records to export", 409
        )

    schema = schema_service.get_version(session, dataset, dataset.current_schema_version)
    declared = [field["name"] for field in schema.definition.get("fields", [])]
    metadata = {
        "dataset_id": str(dataset.id),
        "dataset_name": dataset.name,
        "schema_version": dataset.current_schema_version,
        "classification": classification or "ALL",
        "format": export_format,
        "records": len(rows),
    }

    if export_format == "CSV":
        content = exporter.render_csv(rows, exporter.columns_for(rows, declared))
    else:
        content = exporter.render_json(rows, metadata)

    export = Export(
        dataset_id=dataset.id,
        requested_by=user.id,
        format=export_format,
        classification=classification,
        status="COMPLETED",
        schema_version=dataset.current_schema_version,
    )
    session.add(export)
    session.flush()

    key = f"datasets/{dataset.id}/exports/{export.id}.{EXTENSIONS[export_format]}"
    export.storage_reference = storage.put(key, content)
    audit_service.record(
        session,
        user,
        "export.create",
        "export",
        export.id,
        {"format": export_format, "classification": classification, "records": len(rows)},
    )
    session.commit()
    session.refresh(export)
    return export


def list_exports(
    session: Session,
    user: User,
    dataset_id=None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Export], int]:
    conditions = [Export.dataset_id.in_(visible_dataset_ids(session, user))]
    if dataset_id is not None:
        conditions.append(Export.dataset_id == dataset_id)
    total = session.scalar(select(func.count()).select_from(Export).where(*conditions))
    rows = list(
        session.scalars(
            select(Export)
            .where(*conditions)
            .order_by(Export.created_at, Export.id)
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return rows, total or 0


def get(session: Session, user: User, export_id) -> Export:
    export = session.get(Export, export_id)
    if export is None:
        raise ServiceError("EXPORT_NOT_FOUND", "no export with that id", 404)
    dataset_access(session, user, export.dataset_id)
    return export


def download(session: Session, user: User, export_id, storage: Storage) -> tuple[Export, bytes]:
    export = get(session, user, export_id)
    if not export.storage_reference or not storage.exists(export.storage_reference):
        raise ServiceError("EXPORT_FILE_MISSING", "the exported file is no longer there", 404)
    return export, storage.get(export.storage_reference)
