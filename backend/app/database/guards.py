from sqlalchemy import String, event
from sqlalchemy.orm import Session

# Table -> its (column, width) pairs, computed once. Recomputing per object cost about a
# second on a 10,000-row insert.
_WIDTHS: dict = {}


def _widths_for(table) -> list[tuple[str, int]]:
    cached = _WIDTHS.get(table)
    if cached is None:
        cached = [
            (column.name, column.type.length)
            for column in table.columns
            if isinstance(column.type, String) and column.type.length is not None
        ]
        _WIDTHS[table] = cached
    return cached


@event.listens_for(Session, "before_flush")
def _check_string_widths(session, flush_context, instances) -> None:
    # SQLite ignores VARCHAR(n) and Postgres raises on overflow, so a value that is too long
    # passes every test and fails in production. This makes the two engines agree by
    # refusing the write here, which is what the tests need to see.
    # Everything in a session is a mapped object, so every one has a table.
    for obj in list(session.new) + list(session.dirty):
        table = obj.__table__
        for name, width in _widths_for(table):
            value = getattr(obj, name, None)
            if isinstance(value, str) and len(value) > width:
                raise ValueError(
                    f"{table.name}.{name} holds {len(value)} characters, the column allows {width}"
                )
