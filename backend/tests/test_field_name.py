import pytest

from app.core.errors import field_name


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        (("body", "email"), "email"),
        (("query", "count"), "count"),
        (("body", "records", 3, "amount"), "records.3.amount"),
        (("custom",), "custom"),
        ((), None),
        (("body",), None),
    ],
)
def test_field_name_strips_the_location_prefix(location, expected):
    assert field_name(location) == expected
