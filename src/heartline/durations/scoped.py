"""The heartbeats an engine looks at: a relation narrowed by a scope and a window (section 7.1).

Hackatime narrows a relation before it measures gaps, so the first heartbeat inside a window credits
nothing even when an earlier one exists. Engines build on this so they all narrow the same way.

Numbers go into the SQL as literals and not as bound parameters: DuckDB will not join two relations
that each bind a parameter of the same name, and `compare` joins two credit tables.
"""

from heartline.durations.base import EngineParams
from heartline.durations.scopes import SCOPES


def scoped_rows(relation: str, params: EngineParams) -> str:
    """A SELECT over `relation`, narrowed by the scope and the window."""
    if params.scope not in SCOPES:
        raise ValueError(f"unknown scope {params.scope!r}, available: {', '.join(SCOPES)}")
    conditions = [SCOPES[params.scope]]
    if params.window is not None:
        start, end = (double(value) for value in params.window)
        conditions.append(f"time >= {start} AND time < {end}")
    where = " AND ".join(f"({condition})" for condition in conditions)
    return f"SELECT * FROM {quote_identifier(relation)} WHERE {where}"


def double(value: float) -> str:
    """A SQL DOUBLE for `value`. Parsing the repr is exact, which a DECIMAL literal is not."""
    return f"CAST('{value!r}' AS DOUBLE)"


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def text(value: str) -> str:
    """A SQL string literal."""
    return "'" + value.replace("'", "''") + "'"
