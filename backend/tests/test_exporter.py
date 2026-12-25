from app.processors.exporter import columns_for, render_csv, render_json, safe_cell


def test_a_formula_cell_is_neutralised():
    assert safe_cell("=SUM(A1:A9)") == "'=SUM(A1:A9)"
    assert safe_cell("+1+1") == "'+1+1"
    assert safe_cell("@cmd") == "'@cmd"


def test_an_ordinary_value_is_left_alone():
    assert safe_cell("hello") == "hello"
    assert safe_cell("") == ""
    assert safe_cell(None) == ""


def test_a_negative_number_is_data_not_a_formula():
    assert safe_cell("-5") == "-5"
    assert safe_cell("-12.30") == "-12.30"
    # A minus followed by text is a formula attempt.
    assert safe_cell("-1+2") == "'-1+2"


def test_columns_follow_the_schema_then_any_extra_keys():
    rows = [{"b": 1, "a": 2, "extra": 3}]
    assert columns_for(rows, ["a", "b", "missing"]) == ["a", "b", "extra"]


def test_csv_has_a_header_and_one_row_per_record():
    rows = [{"a": "1", "b": "x"}, {"a": "2", "b": "y"}]
    content = render_csv(rows, ["a", "b"]).decode()
    assert content.splitlines() == ["a,b", "1,x", "2,y"]


def test_csv_neutralises_a_formula_cell():
    content = render_csv([{"a": "=1+1"}], ["a"]).decode()
    assert "'=1+1" in content


def test_json_carries_metadata_and_records():
    import json

    content = render_json([{"a": 1}], {"dataset_name": "sales"})
    body = json.loads(content)
    assert body["metadata"]["dataset_name"] == "sales"
    assert body["records"] == [{"a": 1}]


def test_a_formula_shaped_header_is_neutralised_too():
    # The header is a row of cells; a field named =SUM(A1) would run in a spreadsheet.
    content = render_csv([{"=SUM(A1)": "x"}], ["=SUM(A1)"]).decode()
    assert content.splitlines()[0] == "'=SUM(A1)"
