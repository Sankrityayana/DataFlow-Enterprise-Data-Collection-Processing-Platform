import pytest

from app.core.exceptions import ServiceError
from app.processors.cleaning import apply_operation, duplicate_key, validate_configuration


def test_trim_removes_outer_whitespace():
    assert apply_operation("trim", {}, "  a  ", "string") == ("a", True)


def test_trim_reports_no_change_when_there_is_none():
    assert apply_operation("trim", {}, "a", "string") == ("a", False)


def test_trim_leaves_a_non_string_alone():
    assert apply_operation("trim", {}, 5, "integer") == (5, False)


def test_collapse_spaces_turns_a_run_into_one():
    assert apply_operation("collapse_spaces", {}, "a   b\t c", "string") == ("a b c", True)


def test_collapse_spaces_is_a_no_op_for_clean_text():
    assert apply_operation("collapse_spaces", {}, "a b", "string") == ("a b", False)


def test_case_upper():
    assert apply_operation("case", {"mode": "upper"}, "abc", "string") == ("ABC", True)


def test_case_title():
    assert apply_operation("case", {"mode": "title"}, "abc def", "string") == ("Abc Def", True)


def test_case_leaves_a_non_string_alone():
    assert apply_operation("case", {"mode": "lower"}, 5, "string") == (5, False)


def test_date_format_converts_dd_mm_yyyy():
    assert apply_operation("date_format", {"format": "dd/mm/yyyy"}, "01/12/2026", "date") == (
        "2026-12-01",
        True,
    )


def test_date_format_leaves_an_iso_date_untouched():
    assert apply_operation("date_format", {"format": "dd/mm/yyyy"}, "2026-12-01", "date") == (
        "2026-12-01",
        False,
    )


def test_date_format_leaves_an_unparseable_value_for_validation():
    assert apply_operation("date_format", {"format": "dd/mm/yyyy"}, "not a date", "date") == (
        "not a date",
        False,
    )


def test_date_format_skips_a_blank_value():
    assert apply_operation("date_format", {"format": "dd/mm/yyyy"}, "", "date") == ("", False)


def test_value_map_maps_a_configured_alias():
    config = {"aliases": {"COMP": "COMPLETED"}}
    assert apply_operation("value_map", config, "COMP", "string") == ("COMPLETED", True)


def test_value_map_leaves_an_unknown_value_alone():
    config = {"aliases": {"COMP": "COMPLETED"}}
    assert apply_operation("value_map", config, "UNKNOWN", "string") == ("UNKNOWN", False)


def test_value_map_skips_a_blank_value():
    config = {"aliases": {"COMP": "COMPLETED"}}
    assert apply_operation("value_map", config, "", "string") == ("", False)


def test_default_value_fills_a_missing_value():
    assert apply_operation("default_value", {"value": "0"}, "", "decimal") == ("0", True)


def test_default_value_never_overwrites_a_present_value():
    assert apply_operation("default_value", {"value": "0"}, "5", "decimal") == ("5", False)


def test_type_convert_integer():
    assert apply_operation("type_convert", {}, "12", "integer") == (12, True)


def test_type_convert_leaves_an_invalid_integer_alone():
    assert apply_operation("type_convert", {}, "abc", "integer") == ("abc", False)


def test_type_convert_decimal():
    assert apply_operation("type_convert", {}, "12.50", "decimal") == ("12.50", True)


def test_type_convert_leaves_an_invalid_decimal_alone():
    assert apply_operation("type_convert", {}, "abc", "decimal") == ("abc", False)


def test_type_convert_boolean_words():
    assert apply_operation("type_convert", {}, "yes", "boolean") == (True, True)
    assert apply_operation("type_convert", {}, "no", "boolean") == (False, True)


def test_type_convert_leaves_an_unknown_boolean_word_alone():
    assert apply_operation("type_convert", {}, "maybe", "boolean") == ("maybe", False)


def test_type_convert_ignores_other_types():
    assert apply_operation("type_convert", {}, "abc", "string") == ("abc", False)


def test_type_convert_skips_a_blank_value():
    assert apply_operation("type_convert", {}, "", "integer") == ("", False)


def test_an_unknown_operation_is_refused():
    with pytest.raises(ServiceError) as caught:
        apply_operation("nonsense", {}, "x", "string")
    assert caught.value.code == "INVALID_RULE"


@pytest.mark.parametrize(
    ("operation", "configuration"),
    [
        ("case", {"mode": "sideways"}),
        ("date_format", {"format": "yyyy"}),
        ("value_map", {"aliases": {}}),
        ("default_value", {}),
        ("dedupe", {"keys": []}),
        ("dedupe", {"keys": ["a"], "policy": "KEEP_LAST"}),
    ],
)
def test_a_configuration_that_cannot_work_is_refused(operation, configuration):
    with pytest.raises(ServiceError) as caught:
        validate_configuration(operation, configuration)
    assert caught.value.code == "INVALID_RULE"


@pytest.mark.parametrize(
    ("operation", "configuration"),
    [
        ("trim", {}),
        ("case", {"mode": "upper"}),
        ("date_format", {"format": "dd/mm/yyyy"}),
        ("value_map", {"aliases": {"a": "b"}}),
        ("default_value", {"value": "0"}),
        ("dedupe", {"keys": ["a"]}),
    ],
)
def test_a_valid_configuration_passes(operation, configuration):
    validate_configuration(operation, configuration)


def test_duplicate_key_uses_only_the_chosen_fields():
    row = {"email": "a@example.com", "note": "one"}
    other = {"email": "a@example.com", "note": "two"}
    assert duplicate_key(row, ["email"]) == duplicate_key(other, ["email"])


def test_duplicate_key_trims_values():
    # The key is JSON, so the assertion is that the trimmed value is what went in.
    assert duplicate_key({"email": " a@example.com "}, ["email"]) == duplicate_key(
        {"email": "a@example.com"}, ["email"]
    )


def test_collapse_spaces_leaves_a_non_string_alone():
    assert apply_operation("collapse_spaces", {}, 5, "string") == (5, False)


def test_a_separator_in_a_value_cannot_fake_a_duplicate():
    first = {"x": "a|b", "y": "c"}
    second = {"x": "a", "y": "b|c"}
    assert duplicate_key(first, ["x", "y"]) != duplicate_key(second, ["x", "y"])


def test_a_field_outside_the_keys_does_not_change_the_key():
    assert duplicate_key({"x": "a", "y": "b", "note": "1"}, ["x", "y"]) == duplicate_key(
        {"x": "a", "y": "b", "note": "2"}, ["x", "y"]
    )
