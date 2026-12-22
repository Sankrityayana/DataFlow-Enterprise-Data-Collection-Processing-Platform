from app.processors import cross_rules
from app.processors.validators import validate_record

FIELDS = [
    {"name": "start", "type": "date", "required": False},
    {"name": "end", "type": "date", "required": False},
    {"name": "a", "type": "decimal", "required": False},
    {"name": "b", "type": "decimal", "required": False},
    {"name": "total", "type": "decimal", "required": False},
    {"name": "status", "type": "string", "required": False},
    {"name": "closed_on", "type": "date", "required": False},
]


def codes(issues):
    return [issue.error_code for issue in issues]


def test_date_order_passes_when_the_order_holds():
    rule = {"type": "date_order", "fields": ["start", "end"]}
    assert cross_rules.check({"start": "2026-01-01", "end": "2026-02-01"}, [rule]) == []


def test_date_order_fails_when_start_is_after_end():
    rule = {"type": "date_order", "fields": ["start", "end"]}
    issues = cross_rules.check({"start": "2026-03-01", "end": "2026-02-01"}, [rule])
    assert codes(issues) == ["CROSS_FIELD_VIOLATION"]
    assert "start" in issues[0].field_name and "end" in issues[0].field_name


def test_date_order_skips_a_blank_value():
    rule = {"type": "date_order", "fields": ["start", "end"]}
    assert cross_rules.check({"start": "", "end": "2026-02-01"}, [rule]) == []


def test_sum_equals_passes_within_tolerance():
    rule = {"type": "sum_equals", "fields": ["a", "b"], "target": "total", "tolerance": "0.01"}
    assert cross_rules.check({"a": "1.00", "b": "2.00", "total": "3.005"}, [rule]) == []


def test_sum_equals_fails_outside_tolerance():
    rule = {"type": "sum_equals", "fields": ["a", "b"], "target": "total"}
    issues = cross_rules.check({"a": "1", "b": "2", "total": "9"}, [rule])
    assert codes(issues) == ["CROSS_FIELD_VIOLATION"]


def test_conditional_required_fires_only_when_the_condition_holds():
    rule = {
        "type": "conditional_required",
        "fields": ["closed_on"],
        "when": {"field": "status", "equals": "CLOSED"},
    }
    assert cross_rules.check({"status": "OPEN", "closed_on": ""}, [rule]) == []
    assert codes(cross_rules.check({"status": "CLOSED", "closed_on": ""}, [rule])) == [
        "CROSS_FIELD_VIOLATION"
    ]


def test_compare_fields_with_numbers():
    rule = {"type": "compare_fields", "fields": ["a", "b"], "operator": "lte"}
    assert cross_rules.check({"a": "1", "b": "2"}, [rule]) == []
    assert codes(cross_rules.check({"a": "3", "b": "2"}, [rule])) == ["CROSS_FIELD_VIOLATION"]


def test_compare_fields_with_dates():
    rule = {"type": "compare_fields", "fields": ["start", "end"], "operator": "lt"}
    assert cross_rules.check({"start": "2026-01-01", "end": "2026-02-01"}, [rule]) == []


def test_an_unknown_rule_type_is_ignored_at_check_time():
    assert cross_rules.check({"a": "1"}, [{"type": "nonsense", "fields": ["a"]}]) == []


def test_rules_and_fields_are_checked_together():
    rule = {"type": "date_order", "fields": ["start", "end"]}
    issues = validate_record({"start": "2026-03-01", "end": "2026-02-01"}, FIELDS)
    assert issues == []
    issues = validate_record(
        {"start": "2026-03-01", "end": "2026-02-01"}, FIELDS
    ) + cross_rules.check({"start": "2026-03-01", "end": "2026-02-01"}, [rule])
    assert codes(issues) == ["CROSS_FIELD_VIOLATION"]


def test_date_order_skips_values_that_are_not_dates():
    rule = {"type": "date_order", "fields": ["start", "end"]}
    assert cross_rules.check({"start": "not-a-date", "end": "2026-02-01"}, [rule]) == []


def test_sum_equals_needs_a_target():
    rule = {"type": "sum_equals", "fields": ["a", "b"]}
    assert cross_rules.check({"a": "1", "b": "2"}, [rule]) == []


def test_sum_equals_skips_a_non_numeric_target():
    rule = {"type": "sum_equals", "fields": ["a", "b"], "target": "total"}
    assert cross_rules.check({"a": "1", "b": "2", "total": "n/a"}, [rule]) == []


def test_sum_equals_skips_a_blank_addend():
    rule = {"type": "sum_equals", "fields": ["a", "b"], "target": "total"}
    assert cross_rules.check({"a": "", "b": "2", "total": "2"}, [rule]) == []


def test_conditional_required_passes_when_the_field_is_filled():
    rule = {
        "type": "conditional_required",
        "fields": ["closed_on"],
        "when": {"field": "status", "equals": "CLOSED"},
    }
    assert cross_rules.check({"status": "CLOSED", "closed_on": "2026-01-01"}, [rule]) == []


def test_conditional_required_ignores_a_rule_without_a_watched_field():
    assert (
        cross_rules.check(
            {"status": "CLOSED"}, [{"type": "conditional_required", "fields": ["closed_on"]}]
        )
        == []
    )


def test_compare_fields_skips_values_that_are_neither_number_nor_date():
    rule = {"type": "compare_fields", "fields": ["a", "b"], "operator": "lt"}
    assert cross_rules.check({"a": "abc", "b": "def"}, [rule]) == []


def test_compare_fields_reports_a_failing_date_comparison():
    rule = {"type": "compare_fields", "fields": ["start", "end"], "operator": "lt"}
    issues = cross_rules.check({"start": "2026-05-01", "end": "2026-01-01"}, [rule])
    assert codes(issues) == ["CROSS_FIELD_VIOLATION"]


def test_compare_fields_needs_two_fields():
    assert (
        cross_rules.check(
            {"a": "1"}, [{"type": "compare_fields", "fields": ["a"], "operator": "lt"}]
        )
        == []
    )
