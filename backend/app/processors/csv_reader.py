import csv
import io
from dataclasses import dataclass

from app.core.exceptions import ServiceError

# A cell past this is not a spreadsheet value, it is a file pretending to be one.
MAX_CELL_CHARS = 32_000
MAX_ROWS = 200_000


@dataclass(frozen=True)
class CsvReadResult:
    header: list[str]
    rows: list[dict[str, str]]
    total_rows: int


def read_csv(data: bytes, max_rows: int = MAX_ROWS) -> CsvReadResult:
    # utf-8-sig strips a BOM; without it the first column name is invisible-garbage.
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text, newline=""))

    try:
        header = [column.strip() for column in next(reader)]
    except StopIteration as exc:
        raise ServiceError("EMPTY_FILE", "the file has no header row", 422) from exc

    if not header or any(column == "" for column in header):
        raise ServiceError("INVALID_HEADER", "every column needs a name", 422)
    if len(set(header)) != len(header):
        raise ServiceError("INVALID_HEADER", "the header repeats a column name", 422)

    rows: list[dict[str, str]] = []
    for row_number, values in enumerate(reader, start=1):
        # A row of the wrong width is a structural problem, so it fails the file rather
        # than becoming a quarantined record: the columns cannot be trusted at all.
        if len(values) != len(header):
            raise ServiceError(
                "ROW_WIDTH",
                f"row {row_number} has {len(values)} values, the header has {len(header)}",
                422,
            )
        if any(len(value) > MAX_CELL_CHARS for value in values):
            raise ServiceError(
                "CELL_TOO_LONG",
                f"row {row_number} has a cell over {MAX_CELL_CHARS} characters",
                422,
            )
        rows.append(dict(zip(header, values, strict=True)))
        if len(rows) > max_rows:
            raise ServiceError("TOO_MANY_ROWS", f"the file has more than {max_rows} rows", 422)

    if not rows:
        raise ServiceError("NO_ROWS", "the file has a header but no records", 422)

    return CsvReadResult(header=header, rows=rows, total_rows=len(rows))
