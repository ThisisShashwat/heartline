"""A warning for a window or a scope that leaves no heartbeat, which a table cannot say itself."""

import duckdb

from heartline.commands.options import NEVER
from heartline.commands.render import alert, utc
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.durations.scoped import quote_identifier, scoped_rows
from heartline.store.queries import resolve_subject


def warn_if_nothing_selected(
    con: duckdb.DuckDBPyConnection, subject: str | None, params: EngineParams
) -> None:
    """Say on stderr when the subject has heartbeats and none is inside `params`' window and scope.

    A window after the data, or a mistyped year, gives zeros and empty tables that read as "no
    time" and, for `flags`, as "none with evidence". The count is made with the narrowing the
    engines use, so the two cannot disagree about what is selected. It is skipped when nothing
    narrows, which is every run that gives no `--since`, `--until` or `--scope`.
    """
    if params.window is None and params.scope == "all":
        return
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        [(selected,)] = con.execute(
            f"SELECT count(*) FROM ({scoped_rows(relation, params)})"
        ).fetchall()
        if selected:
            return
        stored = quote_identifier(relation)
        [(total, first, last)] = con.execute(
            f"SELECT count(*), min(time), max(time) FROM {stored}"
        ).fetchall()
    held = utc(first) if first == last else f"{utc(first)} to {utc(last)}"
    heartbeats = "1 heartbeat" if total == 1 else f"{total} heartbeats"
    alert(
        f"warning: subject {subject} has {heartbeats} ({held}) and none is in "
        f"{_asked_for(params)}, so there is nothing to show.",
        err=True,
        style="yellow",
    )


def _asked_for(params: EngineParams) -> str:
    parts = []
    if params.window is not None:
        start, end = params.window
        bounds = [f"since {_when(start)}"] if start != -NEVER else []
        bounds += [f"until {_when(end)}"] if end != NEVER else []
        parts.append("the window " + " ".join(bounds))
    if params.scope != "all":
        parts.append(f"the scope {params.scope}")
    return " and ".join(parts)


def _when(seconds: float) -> str:
    try:
        return utc(seconds)
    except (OverflowError, OSError, ValueError):  # a year past 9999, or not a number
        return f"{seconds:g}"
