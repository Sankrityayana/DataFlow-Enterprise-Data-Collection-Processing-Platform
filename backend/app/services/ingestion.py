import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.core.logging import get_logger
from app.core.settings import get_settings
from app.core.storage import Storage, content_key
from app.models import Dataset, IdempotencyKey, IngestionJob, RawRecord, User
from app.processors.csv_reader import read_csv
from app.processors.json_reader import columns_of, read_json
from app.services import audit as audit_service
from app.services import schemas as schema_service
from app.services import validation as validation_service

ALLOWED_SUFFIXES = (".csv", ".json")
SNIFF_BYTES = 8192
MAX_RECORDS_PER_REQUEST = 1000
# Match the column widths: SQLite ignores them, Postgres raises, so check in code.
MAX_FILENAME_CHARS = 300
MAX_IDEMPOTENCY_KEY_CHARS = 200
# Matches raw_records.record_reference.
MAX_RECORD_REFERENCE_CHARS = 200

logger = get_logger(__name__)


def _suffix(filename: str) -> str:
    position = filename.rfind(".")
    return filename[position:].lower() if position >= 0 else ""


def _replay(session: Session, user: User, key: str) -> IngestionJob | None:
    record = session.scalar(
        select(IdempotencyKey).where(IdempotencyKey.user_id == user.id, IdempotencyKey.key == key)
    )
    if record is None or record.job_id is None:
        return None
    return session.get(IngestionJob, record.job_id)


def _guard_dataset(dataset: Dataset) -> None:
    if dataset.status == "ARCHIVED":
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    if dataset.current_schema_version == 0:
        # Ingesting without a contract would store exactly the unvalidated dump this exists to stop.
        raise ServiceError("SCHEMA_REQUIRED", "define a schema before ingesting", 409)


def _guard_key(key: str | None) -> None:
    if key and len(key) > MAX_IDEMPOTENCY_KEY_CHARS:
        raise ServiceError(
            "IDEMPOTENCY_KEY_TOO_LONG",
            f"the idempotency key exceeds {MAX_IDEMPOTENCY_KEY_CHARS} characters",
            422,
        )


def _check_required(session: Session, dataset: Dataset, present: set[str]) -> None:
    schema = schema_service.get_version(session, dataset, dataset.current_schema_version)
    required = {
        field["name"] for field in schema.definition.get("fields", []) if field.get("required")
    }
    missing = required - present
    if missing:
        raise ServiceError(
            "MISSING_COLUMNS", f"missing required columns: {', '.join(sorted(missing))}", 422
        )


def _persist(
    session: Session,
    user: User,
    dataset: Dataset,
    *,
    source_type: str,
    source_reference: str,
    rows: list[dict[str, Any]],
    content: bytes,
    storage: Storage,
    idempotency_key: str | None,
) -> tuple[IngestionJob, bool]:
    key = content_key(f"datasets/{dataset.id}", content, source_reference)
    storage.put(key, content)

    now = datetime.now(UTC)
    job = IngestionJob(
        dataset_id=dataset.id,
        submitted_by=user.id,
        source_type=source_type,
        source_reference=source_reference,
        storage_key=key,
        content_sha256=hashlib.sha256(content).hexdigest(),
        schema_version=dataset.current_schema_version,
        # PROCESSING until validation finishes: a crash must not leave a job that reads
        # as clean while its records were never checked.
        status="PROCESSING",
        total_records=len(rows),
        processed_records=len(rows),
        rejected_records=0,
        started_at=now,
        completed_at=now,
    )
    session.add(job)
    session.flush()

    session.add_all(
        [
            RawRecord(
                job_id=job.id,
                dataset_id=dataset.id,
                record_reference=str(row.get("record_id", ""))[:MAX_RECORD_REFERENCE_CHARS],
                payload=row,
                row_number=index,
            )
            for index, row in enumerate(rows, start=1)
        ]
    )
    audit_service.record(
        session,
        user,
        "ingestion.submit",
        "ingestion_job",
        job.id,
        {"source_type": source_type, "records": len(rows)},
    )
    if idempotency_key:
        session.add(IdempotencyKey(user_id=user.id, key=idempotency_key, job_id=job.id))

    try:
        session.commit()
    except IntegrityError as exc:
        # Two requests with one key raced past the replay check; the constraint caught it.
        session.rollback()
        raise ServiceError(
            "IDEMPOTENCY_CONFLICT", "that idempotency key is already in use", 409
        ) from exc
    session.refresh(job)
    logger.info(
        "ingestion accepted job=%s dataset=%s source=%s records=%d",
        job.id,
        dataset.id,
        source_type,
        len(rows),
    )
    try:
        validation_service.validate_job(session, job)
    except Exception as exc:
        session.rollback()
        job.status = "FAILED"
        job.error_message = f"validation failed: {exc}"[:1000]
        session.commit()
        raise
    session.refresh(job)
    logger.info(
        "validation finished job=%s status=%s processed=%d rejected=%d",
        job.id,
        job.status,
        job.processed_records,
        job.rejected_records,
    )
    return job, False


def submit_upload(
    session: Session,
    user: User,
    dataset: Dataset,
    filename: str,
    content: bytes,
    storage: Storage,
    idempotency_key: str | None = None,
) -> tuple[IngestionJob, bool]:
    _guard_dataset(dataset)
    _guard_key(idempotency_key)

    if idempotency_key:
        existing = _replay(session, user, idempotency_key)
        if existing is not None:
            return existing, True

    if len(filename) > MAX_FILENAME_CHARS:
        raise ServiceError(
            "FILENAME_TOO_LONG", f"the filename exceeds {MAX_FILENAME_CHARS} characters", 422
        )
    if not content:
        raise ServiceError("EMPTY_FILE", "the file is empty", 422)
    if len(content) > get_settings().upload_max_bytes:
        raise ServiceError(
            "FILE_TOO_LARGE",
            f"the file exceeds the {get_settings().upload_max_bytes} byte limit",
            413,
        )

    suffix = _suffix(filename)
    if suffix not in ALLOWED_SUFFIXES:
        raise ServiceError("UNSUPPORTED_FILE", "only .csv and .json files are accepted", 422)
    if suffix == ".csv" and b"\x00" in content[:SNIFF_BYTES]:
        raise ServiceError("BINARY_FILE", "the file looks binary, not CSV", 422)

    if suffix == ".json":
        parsed = read_json(content)
        rows: list[dict[str, Any]] = parsed.rows
        present = columns_of(rows)
        source_type = "JSON"
    else:
        csv_rows = read_csv(content)
        rows = list(csv_rows.rows)
        present = set(csv_rows.header)
        source_type = "CSV"

    _check_required(session, dataset, present)
    return _persist(
        session,
        user,
        dataset,
        source_type=source_type,
        source_reference=filename,
        rows=rows,
        content=content,
        storage=storage,
        idempotency_key=idempotency_key,
    )


def submit_records(
    session: Session,
    user: User,
    dataset: Dataset,
    records: list[dict[str, Any]],
    source: str,
    storage: Storage,
    idempotency_key: str | None = None,
) -> tuple[IngestionJob, bool]:
    _guard_dataset(dataset)
    _guard_key(idempotency_key)

    if idempotency_key:
        existing = _replay(session, user, idempotency_key)
        if existing is not None:
            return existing, True

    if not records:
        raise ServiceError("NO_ROWS", "no records were submitted", 422)
    if len(records) > MAX_RECORDS_PER_REQUEST:
        raise ServiceError(
            "TOO_MANY_RECORDS",
            f"a request carries at most {MAX_RECORDS_PER_REQUEST} records",
            422,
        )

    rows = [{str(key): value for key, value in record.items()} for record in records]

    # Stored as an object too, so an API submission is as traceable as a file.
    content = json.dumps(rows, separators=(",", ":"), sort_keys=True).encode()
    # The record cap alone bounds nothing: a thousand records can still carry gigabytes.
    if len(content) > get_settings().upload_max_bytes:
        raise ServiceError(
            "REQUEST_TOO_LARGE",
            f"the payload exceeds the {get_settings().upload_max_bytes} byte limit",
            413,
        )

    _check_required(session, dataset, columns_of(rows))
    return _persist(
        session,
        user,
        dataset,
        source_type="API",
        source_reference=source[:MAX_FILENAME_CHARS] or "api",
        rows=rows,
        content=content,
        storage=storage,
        idempotency_key=idempotency_key,
    )


def list_jobs(
    session: Session,
    dataset_ids: list,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IngestionJob], int]:
    # Always filtered, never conditionally: an empty list must mean "nothing visible", and a
    # dropped filter here would show one tenant every other tenant's jobs.
    conditions = [IngestionJob.dataset_id.in_(dataset_ids)]
    total = session.scalar(select(func.count()).select_from(IngestionJob).where(*conditions)) or 0
    rows = session.scalars(
        select(IngestionJob)
        .where(*conditions)
        .order_by(IngestionJob.created_at.desc(), IngestionJob.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total
