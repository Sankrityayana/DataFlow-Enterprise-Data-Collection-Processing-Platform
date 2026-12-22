import pytest

from app.core.exceptions import ServiceError
from app.processors.csv_reader import MAX_CELL_CHARS, read_csv


def test_a_plain_file_is_read_into_rows():
    result = read_csv(b"id,name\n1,Rahul\n2,Anita\n")
    assert result.header == ["id", "name"]
    assert result.total_rows == 2
    assert result.rows[0] == {"id": "1", "name": "Rahul"}


def test_a_bom_does_not_become_part_of_the_first_column():
    # Without utf-8-sig the first header is "\ufeffid" and every required-column check fails.
    result = read_csv("\ufeffid,name\n1,Rahul\n".encode())
    assert result.header == ["id", "name"]


def test_crlf_line_endings_are_handled():
    result = read_csv(b"id,name\r\n1,Rahul\r\n")
    assert result.rows[0]["name"] == "Rahul"


def test_quoted_commas_stay_in_one_cell():
    result = read_csv(b'id,note\n1,"Rahul, Bengaluru"\n')
    assert result.rows[0]["note"] == "Rahul, Bengaluru"


def test_header_names_are_trimmed():
    assert read_csv(b" id , name \n1,Rahul\n").header == ["id", "name"]


def test_an_empty_file_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"")
    assert caught.value.code == "EMPTY_FILE"


def test_a_header_only_file_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"id,name\n")
    assert caught.value.code == "NO_ROWS"


def test_a_duplicate_column_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"id,id\n1,2\n")
    assert caught.value.code == "INVALID_HEADER"


def test_an_unnamed_column_is_refused():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"id,\n1,2\n")
    assert caught.value.code == "INVALID_HEADER"


def test_a_row_with_the_wrong_width_names_the_row():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"id,name\n1\n")
    assert caught.value.code == "ROW_WIDTH"
    assert "row 1" in caught.value.message


def test_a_cell_over_the_cap_is_refused_not_truncated():
    oversized = "x" * (MAX_CELL_CHARS + 1)
    with pytest.raises(ServiceError) as caught:
        read_csv(f"id,note\n1,{oversized}\n".encode())
    assert caught.value.code == "CELL_TOO_LONG"


def test_the_row_cap_is_enforced():
    with pytest.raises(ServiceError) as caught:
        read_csv(b"id\n1\n2\n3\n", max_rows=2)
    assert caught.value.code == "TOO_MANY_ROWS"


def test_invalid_utf8_is_replaced_rather_than_crashing():
    result = read_csv(b"id,name\n1,Ra\xffhul\n")
    assert result.total_rows == 1
