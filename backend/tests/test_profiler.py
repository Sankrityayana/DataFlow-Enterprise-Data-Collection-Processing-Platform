import pytest

from app.processors.profiler import observed_type, profile_field, profile_rows

FIELDS = [
    {"name": "record_id", "type": "integer", "required": True},
    {"name": "email", "type": "email", "required": True},
    {"name": "amount", "type": "decimal"},
    {"name": "note", "type": "string"},
]

ROWS = [
    {"record_id": "1", "email": "a@example.com", "amount": "10.00", "note": "alpha"},
    {"record_id": "2", "email": "b@example.com", "amount": "20.00", "note": "beta"},
    {"record_id": "2", "email": "b@example.com", "amount": "20.00", "note": "beta"},
    {"record_id": "", "email": "c@example.com", "amount": "", "note": ""},
]


def test_total_complete_and_missing_counts():
    profile = profile_rows(ROWS, FIELDS)
    assert profile["total_records"] == 4
    assert profile["complete_records"] == 3
    assert profile["records_with_missing"] == 1


def test_complete_plus_missing_equals_total():
    profile = profile_rows(ROWS, FIELDS)
    assert profile["complete_records"] + profile["records_with_missing"] == profile["total_records"]


def test_an_identical_row_counts_as_one_duplicate():
    profile = profile_rows(ROWS, FIELDS)
    assert profile["duplicate_records"] == 1


def test_field_missing_and_distinct_counts():
    field = profile_field(FIELDS[1], ROWS)
    assert field["present"] == 4
    assert field["missing"] == 0
    assert field["distinct"] == 3


def test_missing_rate_is_a_fraction():
    field = profile_field(FIELDS[0], ROWS)
    assert field["missing"] == 1
    assert field["missing_rate"] == pytest.approx(0.25)


def test_numeric_range_and_mean():
    field = profile_field(FIELDS[2], ROWS)
    assert field["minimum"] == pytest.approx(10.0)
    assert field["maximum"] == pytest.approx(20.0)
    assert field["mean"] == pytest.approx(16.6667, abs=1e-4)


def test_a_text_field_has_no_range():
    field = profile_field(FIELDS[3], ROWS)
    assert "minimum" not in field
    assert "mean" not in field


def test_top_values_are_ordered_by_frequency():
    field = profile_field(FIELDS[3], ROWS)
    assert field["top_values"][0] == {"value": "beta", "count": 2}


def test_observed_types_show_a_number_in_a_text_field():
    rows = [{"note": "123"}, {"note": "abc"}]
    field = profile_field(FIELDS[3], rows)
    assert field["observed_types"] == {"number": 1, "string": 1}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", "empty"),
        (None, "empty"),
        (True, "boolean"),
        (5, "number"),
        ("5.5", "number"),
        ("2026-12-01", "date"),
        ("yes", "boolean"),
        ("hello", "string"),
    ],
)
def test_observed_type_classification(value, expected):
    assert observed_type(value) == expected


def test_an_empty_row_list_yields_zeros():
    profile = profile_rows([], FIELDS)
    assert profile["total_records"] == 0
    assert profile["complete_records"] == 0
    assert profile["duplicate_records"] == 0
    assert all(field["missing_rate"] == 0.0 for field in profile["fields"])


def test_a_boolean_in_a_numeric_field_is_left_out_of_the_range():
    # JSON ingestion can deliver true where the schema says decimal; it is not a number.
    rows = [{"amount": True}, {"amount": "10"}]
    field = profile_field(FIELDS[2], rows)
    assert field["minimum"] == pytest.approx(10.0)
    assert field["maximum"] == pytest.approx(10.0)
    assert field["observed_types"] == {"boolean": 1, "number": 1}


def test_a_value_cannot_imitate_the_duplicate_separator():
    # The signature is canonical JSON, so a value containing punctuation cannot fake a match.
    rows = [{"note": "1', 'b')"}, {"note": "1", "other": "b)"}]
    profile = profile_rows(rows, [{"name": "note", "type": "string"}])
    assert profile["duplicate_records"] == 0
