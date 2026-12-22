from decimal import Decimal

import pytest

from app.processors import validators
from app.processors.validators import Issue, coerce, status_for, validate_record

FIELDS = [
    {"name": "record_id", "type": "integer", "required": True, "unique": True},
    {"name": "email", "type": "email", "required": True},
    {"name": "amount", "type": "decimal", "required": False, "min_value": 0, "max_value": 100},
    {"name": "note", "type": "string", "required": False, "max_length": 5},
    {"name": "status", "type": "string", "required": False, "allowed": ["OPEN", "CLOSED"]},
    {"name": "when", "type": "date", "required": False},
]


def codes(issues):
    return [issue.error_code for issue in issues]


def test_a_clean_record_has_no_issues():
    record = {"record_id": "1", "email": "a@example.com", "amount": "10.5"}
    assert validate_record(record, FIELDS) == []


def test_a_missing_required_field_is_reported():
    issues = validate_record({"record_id": "1"}, FIELDS)
    assert "REQUIRED_FIELD_MISSING" in codes(issues)
    assert issues[0].field_name == "email"


def test_a_whitespace_value_counts_as_missing():
    issues = validate_record({"record_id": "1", "email": "   "}, FIELDS)
    assert "REQUIRED_FIELD_MISSING" in codes(issues)


def test_a_non_numeric_integer_is_a_type_mismatch():
    issues = validate_record({"record_id": "abc", "email": "a@example.com"}, FIELDS)
    assert codes(issues) == ["TYPE_MISMATCH"]
    assert issues[0].original_value == "abc"


def test_a_fractional_integer_is_a_type_mismatch():
    assert codes(validate_record({"record_id": "1.5", "email": "a@example.com"}, FIELDS)) == [
        "TYPE_MISMATCH"
    ]


def test_a_bad_email_is_a_format_failure():
    assert codes(validate_record({"record_id": "1", "email": "nope"}, FIELDS)) == ["FORMAT_INVALID"]


def test_a_value_below_the_minimum_is_a_range_failure():
    issues = validate_record({"record_id": "1", "email": "a@example.com", "amount": "-1"}, FIELDS)
    assert codes(issues) == ["RANGE_VIOLATION"]


def test_a_value_above_the_maximum_is_a_range_failure():
    issues = validate_record({"record_id": "1", "email": "a@example.com", "amount": "101"}, FIELDS)
    assert codes(issues) == ["RANGE_VIOLATION"]


def test_a_string_over_its_length_cap_is_a_length_failure():
    issues = validate_record(
        {"record_id": "1", "email": "a@example.com", "note": "toolong"}, FIELDS
    )
    assert codes(issues) == ["LENGTH_VIOLATION"]


def test_a_value_outside_the_allowed_set_is_rejected():
    issues = validate_record(
        {"record_id": "1", "email": "a@example.com", "status": "PENDING"}, FIELDS
    )
    assert codes(issues) == ["VALUE_NOT_ALLOWED"]


def test_a_non_iso_date_is_a_format_failure():
    issues = validate_record(
        {"record_id": "1", "email": "a@example.com", "when": "01/12/2026"}, FIELDS
    )
    assert codes(issues) == ["FORMAT_INVALID"]


def test_an_iso_date_is_accepted():
    assert (
        validate_record({"record_id": "1", "email": "a@example.com", "when": "2026-12-01"}, FIELDS)
        == []
    )


def test_an_undeclared_column_is_only_a_warning():
    issues = validate_record({"record_id": "1", "email": "a@example.com", "extra": "x"}, FIELDS)
    assert codes(issues) == ["UNEXPECTED_FIELD"]
    assert issues[0].severity == validators.SEVERITY_WARNING
    assert status_for(issues) == "WARNING"


@pytest.mark.parametrize(
    ("value", "ok", "parsed"),
    [
        ("true", True, True),
        ("YES", True, True),
        ("0", True, False),
        ("No", True, False),
        ("maybe", False, None),
    ],
)
def test_boolean_words(value, ok, parsed):
    assert coerce(value, "boolean") == (ok, None if ok else "TYPE_MISMATCH", parsed)


def test_an_infinite_decimal_is_a_type_mismatch():
    ok, _, _ = coerce("NaN", "decimal")
    assert ok is False


def test_parsed_values_come_back_from_coercion():
    assert coerce("12", "integer") == (True, None, 12)
    assert coerce("1.5", "decimal")[2] == Decimal("1.5")
    assert coerce("2026-12-01", "date")[2].isoformat() == "2026-12-01"
    assert coerce("2026-12-01T10:00:00", "datetime")[2].hour == 10
    assert coerce("a@example.com", "email")[2] == "a@example.com"


def test_a_native_integer_and_float_are_handled():
    assert coerce(7, "integer")[2] == 7
    assert coerce(7.0, "integer")[0] is True
    assert coerce(7.5, "integer")[0] is False


def test_a_boolean_is_not_an_integer_or_decimal():
    assert coerce(True, "integer")[0] is False
    assert coerce(True, "decimal")[0] is False


def test_a_non_numeric_decimal_is_a_type_mismatch():
    assert coerce("abc", "decimal")[1] == "TYPE_MISMATCH"


def test_an_unknown_field_type_is_a_type_mismatch():
    assert coerce("x", "mystery")[1] == "TYPE_MISMATCH"


def test_status_prefers_error_over_warning():
    issues = [
        Issue("a", "UNEXPECTED_FIELD", validators.SEVERITY_WARNING, "", None),
        Issue("b", "TYPE_MISMATCH", validators.SEVERITY_ERROR, "", None),
    ]
    assert status_for(issues) == "INVALID"


def test_a_bad_datetime_is_a_format_failure():
    assert coerce("nope", "datetime")[1] == "FORMAT_INVALID"


def test_a_string_shorter_than_its_minimum_is_a_length_failure():
    fields = [{"name": "code", "type": "string", "required": False, "min_length": 3}]
    issues = validate_record({"code": "ab"}, fields)
    assert [issue.error_code for issue in issues] == ["LENGTH_VIOLATION"]
