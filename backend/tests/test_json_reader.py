import pytest

from app.core.exceptions import ServiceError
from app.processors.json_reader import columns_of, read_json


def test_a_bare_array_is_accepted():
    result = read_json(b'[{"id": 1, "name": "Rahul"}]')
    assert result.total_rows == 1
    assert result.rows[0]["name"] == "Rahul"


def test_a_records_wrapper_is_accepted():
    result = read_json(b'{"records": [{"id": 1}]}')
    assert result.total_rows == 1


def test_scalar_types_are_preserved():
    result = read_json(b'[{"amount": 10.5, "ok": true}]')
    assert result.rows[0]["amount"] == 10.5
    assert result.rows[0]["ok"] is True


def test_invalid_json_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_json(b"{not json")
    assert caught.value.code == "INVALID_JSON"


def test_a_dict_without_records_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_json(b'{"data": []}')
    assert caught.value.code == "INVALID_JSON"


def test_a_bare_scalar_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_json(b"42")
    assert caught.value.code == "INVALID_JSON"


def test_an_empty_array_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_json(b"[]")
    assert caught.value.code == "NO_ROWS"


def test_a_non_object_record_names_its_position():
    with pytest.raises(ServiceError) as caught:
        read_json(b'[{"a": 1}, 5]')
    assert caught.value.code == "INVALID_RECORD"
    assert "record 2" in caught.value.message


def test_the_row_cap_is_enforced():
    with pytest.raises(ServiceError) as caught:
        read_json(b'[{"a":1},{"a":2},{"a":3}]', max_rows=2)
    assert caught.value.code == "TOO_MANY_ROWS"


def test_columns_are_unioned_across_records():
    assert columns_of([{"a": 1}, {"b": 2}]) == {"a", "b"}
