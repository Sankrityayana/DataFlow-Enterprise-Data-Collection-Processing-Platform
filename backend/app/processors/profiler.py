import json
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

TOP_VALUES = 5
NUMERIC_TYPES = ("integer", "decimal")
BOOLEAN_WORDS = frozenset({"true", "false", "yes", "no", "y", "n", "t", "f"})


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def observed_type(value: Any) -> str:
    # What the value looks like, not what the schema says: a number in a text column is
    # exactly the kind of surprise a profile exists to surface.
    if _blank(value):
        return "empty"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float | Decimal):
        return "number"
    text = str(value).strip()
    try:
        Decimal(text)
    except (InvalidOperation, ValueError):
        pass
    else:
        return "number"
    for parser in (datetime.fromisoformat, date.fromisoformat):
        try:
            parser(text)
        except ValueError:
            continue
        return "date"
    if text.lower() in BOOLEAN_WORDS:
        return "boolean"
    return "string"


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def profile_field(field: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    name = field["name"]
    values = [row.get(name) for row in rows]
    present = [value for value in values if not _blank(value)]
    observed = Counter(observed_type(value) for value in values)
    keys = sorted(str(value).strip() for value in present)
    top = Counter(keys).most_common(TOP_VALUES)

    profile: dict[str, Any] = {
        "name": name,
        "declared_type": field.get("type", ""),
        "total": len(values),
        "present": len(present),
        "missing": len(values) - len(present),
        "missing_rate": round((len(values) - len(present)) / len(values), 4) if values else 0.0,
        "distinct": len(set(keys)),
        "top_values": [{"value": value, "count": count} for value, count in top],
        "observed_types": dict(observed),
    }

    if field.get("type") in NUMERIC_TYPES:
        numbers = [number for value in present if (number := _number(value)) is not None]
        if numbers:
            profile["minimum"] = float(min(numbers))
            profile["maximum"] = float(max(numbers))
            profile["mean"] = round(float(sum(numbers) / len(numbers)), 4)

    return profile


def _signature(row: dict[str, Any]) -> str:
    # Canonical JSON so two rows with the same pairs in a different order still match,
    # and no value can imitate the separator.
    return json.dumps(
        {str(key): str(value) for key, value in row.items()}, sort_keys=True, ensure_ascii=False
    )


def profile_rows(rows: list[dict[str, Any]], fields: list[dict[str, Any]]) -> dict[str, Any]:
    declared = [field["name"] for field in fields]
    complete = sum(1 for row in rows if all(not _blank(row.get(name)) for name in declared))

    seen: Counter[str] = Counter()
    duplicates = 0
    for row in rows:
        signature = _signature(row)
        if seen[signature]:
            duplicates += 1
        seen[signature] += 1

    return {
        "total_records": len(rows),
        "complete_records": complete,
        "records_with_missing": len(rows) - complete,
        "duplicate_records": duplicates,
        "fields": [profile_field(field, rows) for field in fields],
    }
