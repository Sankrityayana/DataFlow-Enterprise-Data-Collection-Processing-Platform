from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.processors.validators import SEVERITY_ERROR, Issue

OPERATORS = {
    "lt": lambda left, right: left < right,
    "lte": lambda left, right: left <= right,
    "gt": lambda left, right: left > right,
    "gte": lambda left, right: left >= right,
    "eq": lambda left, right: left == right,
}
RULE_TYPES = ("date_order", "sum_equals", "conditional_required", "compare_fields")


def _blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _moment(value: Any) -> date | datetime | None:
    text = str(value).strip()
    for parser in (datetime.fromisoformat, date.fromisoformat):
        try:
            return parser(text)
        except ValueError:
            continue
    return None


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        return None


def _violation(fields: list[str], code: str, message: str, value: Any) -> Issue:
    # validation_issues.field_name is 200 characters; several field names joined can pass it.
    return Issue(", ".join(fields)[:200], code, SEVERITY_ERROR, message, value)


def check(record: dict[str, Any], rules: list[dict[str, Any]]) -> list[Issue]:
    issues: list[Issue] = []
    for rule in rules:
        kind = rule.get("type")
        names = rule.get("fields", [])
        values = [record.get(name) for name in names]

        if kind == "date_order":
            if len(names) != 2 or any(_blank(value) for value in values):
                continue
            first, second = (_moment(value) for value in values)
            if first is None or second is None:
                continue
            if first > second:
                issues.append(
                    _violation(
                        names,
                        "CROSS_FIELD_VIOLATION",
                        f"{names[0]} must not be after {names[1]}",
                        values,
                    )
                )

        elif kind == "sum_equals":
            target = rule.get("target")
            if not target or any(_blank(value) for value in values):
                continue
            total = sum((_number(value) or Decimal(0) for value in values), Decimal(0))
            expected = _number(record.get(target))
            if expected is None:
                continue
            if abs(total - expected) > Decimal(str(rule.get("tolerance", "0"))):
                issues.append(
                    _violation(
                        [*names, target],
                        "CROSS_FIELD_VIOLATION",
                        f"{' + '.join(names)} must equal {target}",
                        {"actual": str(total), "expected": str(expected)},
                    )
                )

        elif kind == "conditional_required":
            when = rule.get("when") or {}
            watched = when.get("field")
            if not watched or str(record.get(watched, "")).strip() != str(when.get("equals", "")):
                continue
            for name in names:
                if _blank(record.get(name)):
                    issues.append(
                        _violation(
                            [name],
                            "CROSS_FIELD_VIOLATION",
                            f"{name} is required when {watched} is {when.get('equals')}",
                            record.get(name),
                        )
                    )

        elif kind == "compare_fields":
            operator = OPERATORS.get(rule.get("operator", ""))
            if len(names) != 2 or operator is None or any(_blank(value) for value in values):
                continue
            left, right = values
            left_number, right_number = _number(left), _number(right)
            if left_number is not None and right_number is not None:
                failed = not operator(left_number, right_number)
            else:
                left_moment, right_moment = _moment(left), _moment(right)
                if left_moment is None or right_moment is None:
                    continue
                failed = not operator(left_moment, right_moment)
            if failed:
                issues.append(
                    _violation(
                        names,
                        "CROSS_FIELD_VIOLATION",
                        f"{names[0]} must be {rule.get('operator')} {names[1]}",
                        values,
                    )
                )
    return issues
