from typing import Any


def success(data: Any = None, message: str = "") -> dict[str, Any]:
    return {"success": True, "data": data, "message": message}


def error(code: str, message: str, field: str | None = None) -> dict[str, Any]:
    return {"success": False, "error": {"code": code, "message": message, "field": field}}
