from app.core.envelope import error, success


def test_success_shape_is_exact():
    assert success({"a": 1}) == {"success": True, "data": {"a": 1}, "message": ""}


def test_error_shape_is_exact():
    assert error("CODE", "boom", "email") == {
        "success": False,
        "error": {"code": "CODE", "message": "boom", "field": "email"},
    }


def test_error_field_defaults_to_none():
    assert error("CODE", "boom")["error"]["field"] is None
