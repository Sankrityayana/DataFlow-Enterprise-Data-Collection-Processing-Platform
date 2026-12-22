import json
from dataclasses import dataclass
from typing import Any

from app.core.exceptions import ServiceError

MAX_ROWS = 200_000


@dataclass(frozen=True)
class JsonReadResult:
    rows: list[dict[str, Any]]
    total_rows: int


def read_json(data: bytes, max_rows: int = MAX_ROWS) -> JsonReadResult:
    try:
        payload = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ServiceError("INVALID_JSON", "the file is not valid JSON", 422) from exc

    if isinstance(payload, dict):
        records = payload.get("records")
        if not isinstance(records, list):
            raise ServiceError(
                "INVALID_JSON", 'expected a list of records or {"records": [...]}', 422
            )
    elif isinstance(payload, list):
        records = payload
    else:
        raise ServiceError("INVALID_JSON", "the file must contain records", 422)

    if not records:
        raise ServiceError("NO_ROWS", "the payload contains no records", 422)
    if len(records) > max_rows:
        raise ServiceError("TOO_MANY_ROWS", f"the payload has more than {max_rows} records", 422)

    rows: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        # A non-object is a structural problem, not a bad field, so it fails the file.
        if not isinstance(record, dict):
            raise ServiceError("INVALID_RECORD", f"record {index} is not an object", 422)
        rows.append({str(key): value for key, value in record.items()})

    return JsonReadResult(rows=rows, total_rows=len(rows))


def columns_of(rows: list[dict[str, Any]]) -> set[str]:
    # Union across records: a column missing from one record is phase 4's problem, but a
    # column missing from every record means the file does not match the schema at all.
    present: set[str] = set()
    for row in rows:
        present.update(row)
    return present
