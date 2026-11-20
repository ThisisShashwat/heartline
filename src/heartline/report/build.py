"""Assemble a reviewer's report from the builders that already exist (backlog T069).

Each part is made by the function that makes the same thing for its command, and nothing here
recomputes a number. What is new is only the order, the options every part shares (`EngineParams`
gives the scope, the window and the zone) and the fixed text of `limits`.
"""

import math
from dataclasses import replace
from itertools import combinations

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.compare import comparison_dict
from heartline.durations.registry import ENGINES
from heartline.durations.report import as_dict as engine_dict
from heartline.durations.report import build_comparison
from heartline.durations.report import build_report as build_engine_report
from heartline.report.limits import LIMITS
from heartline.report.model import (
    Breakdown,
    Comparison,
    Count,
    Days,
    EngineHours,
    Hours,
    Projects,
    Rejection,
    Report,
    Source,
    Window,
)
from heartline.sessions.breakdown import ATTRIBUTIONS, GROUP, build_breakdown
from heartline.sessions.breakdown import as_dict as breakdown_dict
from heartline.sessions.days import as_dict as days_dict
from heartline.sessions.days import build_streak
from heartline.store import queries

DEFAULT_LIMIT = 10  # the most items of a list a report keeps
BREAKDOWN_ENGINE = "hackatime"  # the engine of the project, language and category tables


def build_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    params: EngineParams,
    projects: tuple[str, ...] = (),
    as_of: float | None = None,
    limit: int = DEFAULT_LIMIT,
) -> Report:
    """The report of one subject. `projects` are names to put first in the project tables (a name
    that no heartbeat has is listed as unmatched). `as_of` (epoch seconds) is the moment the
    streak is counted at,
    and is the subject's last heartbeat when left out, so an old export has a streak that means
    something and the same data gives the same report on any day. Raises ValueError for anything
    the user chose wrongly: an unknown subject, a zone, a scope."""
    subject = queries.resolve_subject(con, subject)
    found = queries.stats(con, subject)
    return Report(
        subject=subject,
        source=_source(con, subject, found, limit),
        window=_window(found, params),
        hours=_hours(con, subject, params),
        days=_days(con, subject, params.tz, found.last if as_of is None else as_of),
        projects=_projects(con, subject, params, projects),
        limits=list(LIMITS),
    )


def _projects(
    con: duckdb.DuckDBPyConnection, subject: str, params: EngineParams, names: tuple[str, ...]
) -> Projects:
    ungrouped = replace(params, group_by=())

    def breakdown(by: str, attribution: str) -> Breakdown:
        built = build_breakdown(con, subject, BREAKDOWN_ENGINE, by, attribution, ungrouped)
        return Breakdown.model_validate(breakdown_dict(built))

    named = list(dict.fromkeys(names))
    project = {a: _named_first(breakdown("project", a), named) for a in ATTRIBUTIONS}
    present = {row.value for row in project[GROUP].rows}
    return Projects(
        named=named,
        unmatched=[name for name in named if name not in present],
        project=project,
        language=breakdown("language", GROUP),
        category=breakdown("category", GROUP),
    )


def _named_first(result: Breakdown, names: list[str]) -> Breakdown:
    """The rows with the named projects in front, in the order named, the rest as they were."""
    first = [row for name in names for row in result.rows if row.value == name]
    rest = [row for row in result.rows if row.value not in names]
    return result.model_copy(update={"rows": first + rest})


def _days(con: duckdb.DuckDBPyConnection, subject: str, tz: str, as_of: float) -> Days:
    data = days_dict(build_streak(con, subject, tz, as_of=as_of))
    active = sum(day["counts"] for day in data["days"])
    return Days.model_validate({**data, "active_days": active})


def _hours(con: duckdb.DuckDBPyConnection, subject: str, params: EngineParams) -> Hours:
    """Every engine's total, and every pair of engines compared, over the same heartbeats."""
    ungrouped = replace(params, group_by=())
    names = list(ENGINES)
    engines = [build_engine_report(con, subject, name, ungrouped) for name in names]
    comparisons = [
        build_comparison(con, subject, a, b, ungrouped) for a, b in combinations(names, 2)
    ]
    return Hours(
        engines=[EngineHours.model_validate(engine_dict(engine)) for engine in engines],
        comparisons=[Comparison.model_validate(comparison_dict(*pair)) for pair in comparisons],
    )


def _source(
    con: duckdb.DuckDBPyConnection, subject: str, found: queries.Stats, limit: int
) -> Source:
    totals = queries.import_totals(con, subject)
    formats = [Count(value=value, rows=rows) for value, rows in found.counts["source_format"]]
    notes = queries.synthetic_notes(con, subject)
    return Source(
        rows=found.rows,
        imports=totals.imports,
        rows_read=totals.rows_read,
        rows_inserted=totals.rows_inserted,
        rows_duplicate=totals.rows_duplicate,
        rows_rejected=totals.rows_rejected,
        formats=formats,
        rejects=[
            Rejection(reason=r, rows=n) for r, n in queries.reject_reasons(con, subject, limit)
        ],
        synthetic=any(count.value == "synthetic" for count in formats) or bool(notes),
        synthetic_notes=notes,
    )


def _window(found: queries.Stats, params: EngineParams) -> Window:
    since, until = params.window or (None, None)
    return Window(
        first=found.first,
        last=found.last,
        since=_bound(since),
        until=_bound(until),
        tz=params.tz,
        scope=params.scope,
    )


def _bound(seconds: float | None) -> float | None:
    """An open end of a window is infinite in the engines and null in JSON."""
    return None if seconds is None or math.isinf(seconds) else seconds
