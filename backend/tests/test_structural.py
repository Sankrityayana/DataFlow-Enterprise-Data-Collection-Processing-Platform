"""Guards against whole classes of defect, not individual cases."""

from sqlalchemy import String

from app.database.base import Base
from app.main import create_app

# Every table must be readable through some route, or be declared internal with a reason.
READERS = {
    "users": "/auth/me",
    "datasets": "/datasets",
    "dataset_schemas": "/schemas",
    "dataset_permissions": "/permissions",
    "ingestion_jobs": "/ingestions",
    "raw_records": "/records",
    "validation_issues": "/issues",
    "audit_logs": "/audit-logs",
    "cleaning_rules": "/cleaning-rules",
    "processed_records": "/processed-records",
    "transformation_logs": "/transformations",
    "quarantine_records": "/quarantine",
    "exports": "/exports",
}
INTERNAL = {
    "refresh_tokens": "token hashes are never returned to a client",
    "idempotency_keys": "bookkeeping for retries, not data anyone reads",
}


def test_every_table_is_either_readable_or_declared_internal():
    tables = set(Base.metadata.tables)
    unknown = tables - set(READERS) - set(INTERNAL)
    assert unknown == set(), f"no reader and no reason given for: {sorted(unknown)}"


def test_every_declared_reader_is_a_real_route():
    paths = set(create_app().openapi()["paths"])
    missing = [
        (table, fragment)
        for table, fragment in READERS.items()
        if not any(fragment in path for path in paths)
    ]
    assert missing == [], f"routes that do not exist: {missing}"


def test_the_reader_list_has_no_stale_entries():
    stale = (set(READERS) | set(INTERNAL)) - set(Base.metadata.tables)
    assert stale == set(), f"listed but no longer a table: {sorted(stale)}"


# How each String column is kept inside its width. A new column fails this test until
# someone decides the answer, which is the point.
BOUNDED_BY = {
    "enum": "value comes from a constant the code controls",
    "validated": "a length check or slice at the boundary that writes it",
    "generated": "produced by the code itself: uuid text, hash, or fixed key",
}
WIDTHS = {
    ("audit_logs", "actor_email"): "validated",
    ("audit_logs", "action"): "enum",
    ("audit_logs", "entity_type"): "enum",
    ("audit_logs", "entity_id"): "validated",
    ("cleaning_rules", "rule_name"): "validated",
    ("cleaning_rules", "field_name"): "validated",
    ("cleaning_rules", "operation"): "enum",
    ("dataset_permissions", "level"): "enum",
    ("datasets", "name"): "validated",
    ("datasets", "source_type"): "enum",
    ("datasets", "status"): "enum",
    ("idempotency_keys", "key"): "validated",
    ("ingestion_jobs", "source_type"): "enum",
    ("ingestion_jobs", "source_reference"): "validated",
    ("ingestion_jobs", "storage_key"): "generated",
    ("ingestion_jobs", "content_sha256"): "generated",
    ("ingestion_jobs", "status"): "enum",
    ("processed_records", "classification"): "enum",
    ("processed_records", "reason"): "validated",
    ("raw_records", "record_reference"): "validated",
    ("raw_records", "validation_status"): "enum",
    ("refresh_tokens", "token_hash"): "generated",
    ("transformation_logs", "field_name"): "validated",
    ("quarantine_records", "status"): "enum",
    ("exports", "format"): "enum",
    ("exports", "classification"): "enum",
    ("exports", "status"): "enum",
    ("exports", "storage_reference"): "generated",
    ("users", "email"): "validated",
    ("users", "password_hash"): "generated",
    ("users", "role"): "enum",
    ("validation_issues", "field_name"): "validated",
    ("validation_issues", "error_code"): "enum",
    ("validation_issues", "severity"): "enum",
}


def test_every_bounded_string_column_declares_how_it_is_kept_in_its_width():
    columns = {
        (name, column.name)
        for name, table in Base.metadata.tables.items()
        for column in table.columns
        if isinstance(column.type, String) and column.type.length is not None
    }
    unlisted = columns - set(WIDTHS)
    assert unlisted == set(), f"no width decision recorded for: {sorted(unlisted)}"
    stale = set(WIDTHS) - columns
    assert stale == set(), f"listed but no such column: {sorted(stale)}"
    unknown_reason = set(WIDTHS.values()) - set(BOUNDED_BY)
    assert unknown_reason == set()
