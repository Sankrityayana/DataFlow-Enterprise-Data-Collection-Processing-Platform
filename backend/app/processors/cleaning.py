import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.exceptions import ServiceError

CASE_MODES = ("upper", "lower", "title")
DUPLICATE_POLICIES = ("KEEP_FIRST", "REJECT_NEW", "QUARANTINE_NEW")
DATE_FORMATS = {
    "dd/mm/yyyy": "%d/%m/%Y",
    "mm/dd/yyyy": "%m/%d/%Y",
    "dd-mm-yyyy": "%d-%m-%Y",
    "yyyy-mm-dd": "%Y-%m-%d",
}
VALUE_OPERATIONS = (
    "trim",
    "collapse_spaces",
    "case",
    "date_format",
    "value_map",
    "default_value",
    "type_convert",
)
OPERATIONS = (*VALUE_OPERATIONS, "dedupe")
TRUE_WORDS = frozenset({"true", "1", "yes", "y", "t"})
FALSE_WORDS = frozenset({"false", "0", "no", "n", "f"})


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def validate_configuration(operation: str, configuration: dict, field: str = "") -> None:
    # A rule whose configuration cannot work is a rule that silently does nothing.
    where = field or "configuration"
    if operation == "case":
        if configuration.get("mode") not in CASE_MODES:
            raise ServiceError(
                "INVALID_RULE", f"mode must be one of {', '.join(CASE_MODES)}", 422, where
            )
    elif operation == "date_format":
        if configuration.get("format") not in DATE_FORMATS:
            raise ServiceError(
                "INVALID_RULE",
                f"format must be one of {', '.join(DATE_FORMATS)}",
                422,
                where,
            )
    elif operation == "value_map":
        aliases = configuration.get("aliases")
        if not isinstance(aliases, dict) or not aliases:
            raise ServiceError(
                "INVALID_RULE", "value_map needs a non-empty aliases map", 422, where
            )
    elif operation == "default_value":
        if "value" not in configuration:
            raise ServiceError("INVALID_RULE", "default_value needs a value", 422, where)
    elif operation == "dedupe":
        keys = configuration.get("keys")
        if not isinstance(keys, list) or not keys:
            raise ServiceError("INVALID_RULE", "dedupe needs at least one key", 422, where)
        if configuration.get("policy", "QUARANTINE_NEW") not in DUPLICATE_POLICIES:
            raise ServiceError(
                "INVALID_RULE",
                f"policy must be one of {', '.join(DUPLICATE_POLICIES)}",
                422,
                where,
            )


def trim(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if not isinstance(value, str):
        return value, False
    trimmed = value.strip()
    return trimmed, trimmed != value


def collapse_spaces(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if not isinstance(value, str):
        return value, False
    collapsed = re.sub(r"\s+", " ", value).strip()
    return collapsed, collapsed != value


def case(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if not isinstance(value, str):
        return value, False
    mode = configuration["mode"]
    converted = {"upper": str.upper, "lower": str.lower, "title": str.title}[mode](value)
    return converted, converted != value


def date_format(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if _blank(value):
        return value, False
    try:
        parsed = datetime.strptime(str(value).strip(), DATE_FORMATS[configuration["format"]])
    except ValueError:
        # An unparseable value is left for validation to reject, not guessed at.
        return value, False
    converted = parsed.date().isoformat()
    return converted, converted != str(value)


def value_map(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if _blank(value):
        return value, False
    aliases = configuration["aliases"]
    key = str(value).strip()
    if key in aliases:
        return aliases[key], aliases[key] != value
    # Only configured aliases are mapped: an unknown category is not guessed at.
    return value, False


def default_value(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if not _blank(value):
        return value, False
    return configuration["value"], True


def type_convert(configuration: dict, value: Any, field_type: str) -> tuple[Any, bool]:
    if _blank(value):
        return value, False
    if field_type == "integer":
        try:
            return int(str(value).strip()), True
        except ValueError:
            return value, False
    if field_type == "decimal":
        try:
            return str(Decimal(str(value).strip())), True
        except (InvalidOperation, ValueError):
            return value, False
    if field_type == "boolean":
        word = str(value).strip().lower()
        if word in TRUE_WORDS:
            return True, True
        if word in FALSE_WORDS:
            return False, True
        return value, False
    return value, False


HANDLERS = {
    "trim": trim,
    "collapse_spaces": collapse_spaces,
    "case": case,
    "date_format": date_format,
    "value_map": value_map,
    "default_value": default_value,
    "type_convert": type_convert,
}


def apply_operation(
    operation: str, configuration: dict, value: Any, field_type: str
) -> tuple[Any, bool]:
    handler = HANDLERS.get(operation)
    if handler is None:
        raise ServiceError("INVALID_RULE", f"unknown operation {operation!r}", 422)
    return handler(configuration, value, field_type)


def duplicate_key(row: dict[str, Any], keys: list[str]) -> str:
    # Only the chosen business keys decide a duplicate, so two rows differing elsewhere
    # still collide. Canonical JSON, not a joined string: with a separator, a value
    # containing that character would make two different rows look identical.
    return json.dumps([str(row.get(key, "")).strip() for key in keys], ensure_ascii=False)
