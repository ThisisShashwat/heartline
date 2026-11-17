"""The heartbeats an engine looks at: a relation narrowed by a scope and a window (section 7.1).

Hackatime narrows a relation before it measures gaps, so the first heartbeat inside a window credits
nothing even when an earlier one exists. Engines build on this so they all narrow the same way.
"""

from heartline.durations.base import EngineParams
from heartline.durations.scopes import SCOPES


def scoped_rows(relation: str, params: EngineParams) -> tuple[str, dict]:
    """A SELECT over `relation` and the named parameters it uses."""
    if params.scope not in SCOPES:
        raise ValueError(f"unknown scope {params.scope!r}, available: {', '.join(SCOPES)}")
    conditions = [SCOPES[params.scope]]
    parameters = {}
    if params.window is not None:
        conditions.append("time >= $window_start AND time < $window_end")
        parameters = dict(zip(("window_start", "window_end"), params.window, strict=True))
    where = " AND ".join(f"({condition})" for condition in conditions)
    return f"SELECT * FROM {quote_identifier(relation)} WHERE {where}", parameters


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
