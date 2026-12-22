import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

SEVERITY_ERROR = "ERROR"
SEVERITY_WARNING = "WARNING"

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TRUE_WORDS = frozenset({"true", "1", "yes", "y", "t"})
FALSE_WORDS = frozenset({"false", "0", "no", "n", "f"})


@dataclass(frozen=True)
class Issue:
    field_name: str
    error_code: str
    severity: str
    message: str
    original_value: Any


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def coerce(value: Any, field_type: str) -> tuple[bool, str | None, Any]:
    # Returns (ok, error_code, parsed). Parsed is what the range checks compare, so the
    # caller never re-parses and never has to handle a value coercion already accepted.
    # Only ISO dates are accepted: alternate formats are a cleaning rule, and guessing
    # between dd/mm and mm/dd would silently swap dates.
    if field_type == "string":
        return True, None, str(value)
    if field_type == "integer":
        if isinstance(value, bool):
            return False, "TYPE_MISMATCH", None
        if isinstance(value, int):
            return True, None, value
        if isinstance(value, float):
            if value.is_integer():
                return True, None, int(value)
            return False, "TYPE_MISMATCH", None
        try:
            return True, None, int(str(value).strip())
        except (TypeError, ValueError):
            return False, "TYPE_MISMATCH", None
    if field_type == "decimal":
        if isinstance(value, bool):
            return False, "TYPE_MISMATCH", None
        try:
            number = Decimal(str(value).strip())
        except (InvalidOperation, TypeError, ValueError):
            return False, "TYPE_MISMATCH", None
        if not number.is_finite():
            return False, "TYPE_MISMATCH", None
        return True, None, number
    if field_type == "boolean":
        word = str(value).strip().lower()
        if word in TRUE_WORDS:
            return True, None, True
        if word in FALSE_WORDS:
            return True, None, False
        return False, "TYPE_MISMATCH", None
    if field_type == "date":
        try:
            return True, None, date.fromisoformat(str(value).strip())
        except (TypeError, ValueError):
            return False, "FORMAT_INVALID", None
    if field_type == "datetime":
        try:
            return True, None, datetime.fromisoformat(str(value).strip())
        except (TypeError, ValueError):
            return False, "FORMAT_INVALID", None
    if field_type == "email":
        candidate = str(value).strip()
        if EMAIL.match(candidate):
            return True, None, candidate
        return False, "FORMAT_INVALID", None
    return False, "TYPE_MISMATCH", None


def check_field(record: dict[str, Any], field: dict[str, Any]) -> list[Issue]:
    name = field["name"]
    field_type = field["type"]
    raw = record.get(name)
    issues: list[Issue] = []

    if _blank(raw):
        if field.get("required"):
            issues.append(
                Issue(name, "REQUIRED_FIELD_MISSING", SEVERITY_ERROR, f"{name} is required", raw)
            )
        return issues

    ok, code, parsed = coerce(raw, field_type)
    if not ok:
        issues.append(
            Issue(
                name,
                code or "TYPE_MISMATCH",
                SEVERITY_ERROR,
                f"{name} is not a valid {field_type}",
                raw,
            )
        )
        return issues

    if field_type in ("integer", "decimal"):
        if "min_value" in field and Decimal(str(parsed)) < Decimal(str(field["min_value"])):
            issues.append(
                Issue(name, "RANGE_VIOLATION", SEVERITY_ERROR, f"{name} is below the minimum", raw)
            )
        if "max_value" in field and Decimal(str(parsed)) > Decimal(str(field["max_value"])):
            issues.append(
                Issue(name, "RANGE_VIOLATION", SEVERITY_ERROR, f"{name} is above the maximum", raw)
            )

    if field_type == "string":
        text = str(parsed)
        if "min_length" in field and len(text) < field["min_length"]:
            issues.append(
                Issue(
                    name, "LENGTH_VIOLATION", SEVERITY_ERROR, f"{name} is shorter than allowed", raw
                )
            )
        if "max_length" in field and len(text) > field["max_length"]:
            issues.append(
                Issue(
                    name, "LENGTH_VIOLATION", SEVERITY_ERROR, f"{name} is longer than allowed", raw
                )
            )

    allowed = field.get("allowed")
    if allowed and str(raw).strip() not in {str(item) for item in allowed}:
        issues.append(
            Issue(name, "VALUE_NOT_ALLOWED", SEVERITY_ERROR, f"{name} is not an allowed value", raw)
        )

    return issues


def check_unexpected(record: dict[str, Any], declared: set[str]) -> list[Issue]:
    # A column nobody declared is a warning, not a rejection: the value is still stored.
    return [
        Issue(name, "UNEXPECTED_FIELD", SEVERITY_WARNING, f"{name} is not in the schema", value)
        for name, value in record.items()
        if name not in declared
    ]


def validate_record(record: dict[str, Any], fields: list[dict[str, Any]]) -> list[Issue]:
    declared = {field["name"] for field in fields}
    issues: list[Issue] = []
    for field in fields:
        issues.extend(check_field(record, field))
    issues.extend(check_unexpected(record, declared))
    return issues


def status_for(issues: list[Issue]) -> str:
    if any(issue.severity == SEVERITY_ERROR for issue in issues):
        return "INVALID"
    if issues:
        return "WARNING"
    return "VALID"
