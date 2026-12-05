"""A warning for a window or a scope that leaves no heartbeat, which a table cannot say itself."""

import duckdb

from heartline.commands.options import NEVER
from heartline.commands.render import alert, utc
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.durations.scoped import quote_identifier, scoped_rows
from heartline.store.queries import SubjectRows, resolve_subject, subject_rows

NAMED = 5  # the subjects a warning names before it says "and N more"


def warn_if_nothing_selected(
    con: duckdb.DuckDBPyConnection, subject: str | None, params: EngineParams
) -> None:
    """Say on stderr when the subject has heartbeats and none is inside `params`' window and scope.

    A window after the data, or a mistyped year, gives zeros and empty tables that read as "no
    time" and, for `flags`, as "none with evidence". The count is made with the narrowing the
    engines use, so the two cannot disagree about what is selected. It is skipped when nothing
    narrows, which is every run that gives no `--since`, `--until` or `--scope`.
    """
    if not _narrows(params):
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
    _nothing(
        f"subject {subject} has {_held(total, first, last)} and none is in {_asked_for(params)}"
    )


def warn_if_cohort_selects_nothing(con: duckdb.DuckDBPyConnection, params: EngineParams) -> None:
    """The same for the commands that read every subject: say on stderr which subjects have
    heartbeats and none inside `params`' window and scope.

    Every subject is a row of `cohort table` and a report of `report --all` whatever the window
    leaves of it, with zeros that read as no time, and `cohort flags` counts it among the subjects
    with no evidence. One query counts them all, with the narrowing the engines use.
    """
    if not _narrows(params):
        return
    stored = subject_rows(con)
    selected = dict(
        con.execute(
            f"SELECT subject, count(*) FROM ({scoped_rows('heartbeats', params)}) GROUP BY subject"
        ).fetchall()
    )
    empty = [row for row in stored if row.subject not in selected]
    if not empty:
        return
    asked = _asked_for(params)
    if len(empty) == len(stored):
        first, last = min(row.first for row in stored), max(row.last for row in stored)
        held = _held(sum(row.rows for row in stored), first, last)
        who = (
            f"subject {stored[0].subject} has"
            if len(stored) == 1
            else f"the {len(stored)} subjects have"
        )
        _nothing(f"{who} {held} and none is in {asked}")
    else:
        _say(f"{_of(len(empty), len(stored))} no heartbeat in {asked}: {_named(empty)}.")


def _narrows(params: EngineParams) -> bool:
    return params.window is not None or params.scope != "all"


def _nothing(sentence: str) -> None:
    _say(f"{sentence}, so there is nothing to show.")


def _say(sentence: str) -> None:
    alert(f"warning: {sentence}", err=True, style="yellow")


def _held(total: int, first: float, last: float) -> str:
    heartbeats = "1 heartbeat" if total == 1 else f"{total} heartbeats"
    return f"{heartbeats} ({utc(first) if first == last else f'{utc(first)} to {utc(last)}'})"


def _of(count: int, total: int) -> str:
    return f"{count} of {total} subjects {'has' if count == 1 else 'have'}"


def _named(rows: list[SubjectRows]) -> str:
    names = [row.subject for row in rows[:NAMED]]
    more = len(rows) - len(names)
    return ", ".join(names) + (f" and {more} more" if more else "")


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
