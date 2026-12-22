from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.models import Dataset, DatasetSchema, User

FIELD_TYPES = ("string", "integer", "decimal", "boolean", "date", "datetime", "email")


def _validate(definition: dict) -> None:
    fields = definition.get("fields")
    if not isinstance(fields, list) or not fields:
        raise ServiceError("INVALID_SCHEMA", "a schema needs at least one field", 422, "fields")
    names = set()
    for index, field in enumerate(fields):
        if not isinstance(field, dict) or not field.get("name"):
            raise ServiceError(
                "INVALID_SCHEMA", "every field needs a name", 422, f"fields.{index}.name"
            )
        name = field["name"]
        if name in names:
            raise ServiceError(
                "INVALID_SCHEMA", f"duplicate field {name}", 422, f"fields.{index}.name"
            )
        names.add(name)
        field_type = field.get("type")
        if field_type not in FIELD_TYPES:
            raise ServiceError(
                "INVALID_SCHEMA",
                f"unknown type {field_type!r}",
                422,
                f"fields.{index}.type",
            )


def create_version(
    session: Session, dataset: Dataset, author: User, definition: dict
) -> DatasetSchema:
    if dataset.status == "ARCHIVED":
        # Archived means frozen: a new schema would invite the ingestion it no longer accepts.
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    _validate(definition)
    next_version = dataset.current_schema_version + 1
    schema = DatasetSchema(
        dataset_id=dataset.id,
        version=next_version,
        definition=definition,
        created_by=author.id,
    )
    session.add(schema)
    # Published versions are immutable; a change is a new version and nothing else.
    dataset.current_schema_version = next_version
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ServiceError(
            "SCHEMA_VERSION_CONFLICT", "another version was published at the same time", 409
        ) from exc
    session.refresh(schema)
    return schema


def list_versions(session: Session, dataset: Dataset) -> list[DatasetSchema]:
    return list(
        session.scalars(
            select(DatasetSchema)
            .where(DatasetSchema.dataset_id == dataset.id)
            .order_by(DatasetSchema.version)
        ).all()
    )


def get_version(session: Session, dataset: Dataset, version: int) -> DatasetSchema:
    schema = session.scalar(
        select(DatasetSchema).where(
            DatasetSchema.dataset_id == dataset.id, DatasetSchema.version == version
        )
    )
    if schema is None:
        raise ServiceError("SCHEMA_NOT_FOUND", "no schema with that version", 404)
    return schema
