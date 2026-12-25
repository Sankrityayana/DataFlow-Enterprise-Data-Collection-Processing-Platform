import csv
import io
import json
import re
from typing import Any

# A spreadsheet reads a cell starting with one of these as a formula. The prefix stops that.
UNSAFE_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
PLAIN_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def safe_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if not text:
        return text
    # A negative number is data, not a formula, so it is left alone.
    if text[0] in UNSAFE_PREFIXES and not PLAIN_NUMBER.match(text):
        return "'" + text
    return text


def columns_for(rows: list[dict[str, Any]], declared: list[str]) -> list[str]:
    seen = {key for row in rows for key in row}
    ordered = [name for name in declared if name in seen]
    extras = sorted(seen - set(ordered))
    return ordered + extras


def render_csv(rows: list[dict[str, Any]], columns: list[str]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    # The header is a row of cells too: a field named =SUM(A1) would run in a spreadsheet.
    writer.writerow([safe_cell(column) for column in columns])
    for row in rows:
        writer.writerow([safe_cell(row.get(column, "")) for column in columns])
    return buffer.getvalue().encode("utf-8")


def render_json(rows: list[dict[str, Any]], metadata: dict[str, Any]) -> bytes:
    return json.dumps({"metadata": metadata, "records": rows}, indent=2, default=str).encode(
        "utf-8"
    )
