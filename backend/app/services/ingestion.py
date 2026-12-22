import hashlib
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ServiceError
from app.core.settings import get_settings
from app.core.storage import Storage, content_key
from app.models import Dataset, IdempotencyKey, IngestionJob, RawRecord, User
from app.processors.csv_reader import read_csv
from app.services import schemas as schema_service

ALLOWED_SUFFIXES = (".csv",)
SNIFF_BYTES = 8192
# Match the column widths: SQLite ignores them, Postgres raises, so check in code.
MAX_FILENAME_CHARS = 300
MAX_IDEMPOTENCY_KEY_CHARS = 200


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


def _required_columns(session: Session, dataset: Dataset) -> set[str]:
    schema = schema_service.get_version(session, dataset, dataset.current_schema_version)
    fields = schema.definition.get("fields", [])
    return {field["name"] for field in fields if field.get("required")}


def submit_csv(
    session: Session,
    user: User,
    dataset: Dataset,
    filename: str,
    content: bytes,
    storage: Storage,
    idempotency_key: str | None = None,
) -> tuple[IngestionJob, bool]:
    if dataset.status == "ARCHIVED":
        raise ServiceError("DATASET_ARCHIVED", "this dataset is archived", 409)
    if dataset.current_schema_version == 0:
        # Ingesting without a contract would store exactly the unvalidated dump this exists to stop.
        raise ServiceError("SCHEMA_REQUIRED", "define a schema before ingesting", 409)

    if idempotency_key:
        if len(idempotency_key) > MAX_IDEMPOTENCY_KEY_CHARS:
            raise ServiceError(
                "IDEMPOTENCY_KEY_TOO_LONG",
                f"the idempotency key exceeds {MAX_IDEMPOTENCY_KEY_CHARS} characters",
                422,
            )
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
    if _suffix(filename) not in ALLOWED_SUFFIXES:
        raise ServiceError("UNSUPPORTED_FILE", "only .csv files are accepted", 422)
    if b"\x00" in content[:SNIFF_BYTES]:
        raise ServiceError("BINARY_FILE", "the file looks binary, not CSV", 422)

    parsed = read_csv(content)
    missing = _required_columns(session, dataset) - set(parsed.header)
    if missing:
        raise ServiceError(
            "MISSING_COLUMNS", f"missing required columns: {', '.join(sorted(missing))}", 422
        )

    digest = hashlib.sha256(content).hexdigest()
    key = content_key(f"datasets/{dataset.id}", content, filename)
    storage.put(key, content)

    now = datetime.now(UTC)
    job = IngestionJob(
        dataset_id=dataset.id,
        submitted_by=user.id,
        source_type="CSV",
        source_reference=filename,
        storage_key=key,
        content_sha256=digest,
        # Parsing is synchronous until the worker exists in phase 7.
        status="COMPLETED",
        total_records=parsed.total_rows,
        processed_records=parsed.total_rows,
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
                record_reference=str(row.get("record_id", "")),
                payload=row,
                row_number=index,
            )
            for index, row in enumerate(parsed.rows, start=1)
        ]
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
    return job, False


def list_jobs(
    session: Session,
    dataset_ids: list,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IngestionJob], int]:
    from sqlalchemy import func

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
