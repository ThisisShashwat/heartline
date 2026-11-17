"""The heartbeats an engine looks at: a relation narrowed by a window (architecture.md section 7.1).

Hackatime narrows a relation before it measures gaps, so the first heartbeat inside a window credits
nothing even when an earlier one exists. Engines build on this so they all narrow the same way.
"""

from heartline.durations.base import EngineParams

SCOPES = ("all",)


def scoped_rows(relation: str, params: EngineParams) -> tuple[str, dict]:
    """A SELECT over `relation` and the named parameters it uses."""
    if params.scope not in SCOPES:
        raise ValueError(f"unknown scope {params.scope!r}, available: {', '.join(SCOPES)}")
    table = quote_identifier(relation)
    if params.window is None:
        return f"SELECT * FROM {table}", {}
    start, end = params.window
    return (
        f"SELECT * FROM {table} WHERE time >= $window_start AND time < $window_end",
        {"window_start": start, "window_end": end},
    )


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
