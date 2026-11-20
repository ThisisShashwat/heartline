"""Assemble a reviewer's report from the builders that already exist (backlog T069).

Each part is made by the function that makes the same thing for its command, and nothing here
recomputes a number. What is new is only the order, the options every part shares (`EngineParams`
gives the scope, the window and the zone) and the fixed text of `limits`.
"""

import math
from collections.abc import Mapping
from dataclasses import replace
from itertools import combinations

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.compare import compare_credits, comparison_dict
from heartline.durations.registry import ENGINES, get_engine
from heartline.durations.report import as_dict as engine_dict
from heartline.durations.report import credit_tables, subject_relation, ungrouped_report
from heartline.flags.evaluate import build_flag_report
from heartline.flags.report import as_dict as flags_dict
from heartline.report.limits import LIMITS
from heartline.report.model import (
    Breakdown,
    Comparison,
    Count,
    Days,
    EngineHours,
    Flags,
    Gaps,
    Hours,
    Projects,
    Rejection,
    Report,
    Rhythm,
    Sessions,
    Source,
    Window,
)
from heartline.sessions.breakdown import ATTRIBUTIONS, GROUP, build_breakdown
from heartline.sessions.breakdown import as_dict as breakdown_dict
from heartline.sessions.days import as_dict as days_dict
from heartline.sessions.days import build_streak
from heartline.sessions.gaps import as_dict as gaps_dict
from heartline.sessions.gaps import build_gap_report
from heartline.sessions.metrics import as_dict as sessions_dict
from heartline.sessions.metrics import build_session_report
from heartline.sessions.rhythm import as_dict as rhythm_dict
from heartline.sessions.rhythm import build_rhythm
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store import queries

DEFAULT_LIMIT = 10  # the most items of a list a report keeps
REFERENCE_ENGINE = (
    "hackatime"  # ranks the sessions and fills the project, language, category tables
)


def build_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    params: EngineParams,
    projects: tuple[str, ...] = (),
    as_of: float | None = None,
    limit: int = DEFAULT_LIMIT,
    threshold: float = DEFAULT_THRESHOLD_S,
    overrides: Mapping[str, Mapping[str, float]] | None = None,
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
        sessions=_sessions(con, subject, params, threshold, limit),
        gaps=_gaps(con, subject, params, limit),
        flags=_flags(con, subject, params, limit, overrides, threshold),
        rhythm=Rhythm.model_validate(
            rhythm_dict(build_rhythm(con, subject, REFERENCE_ENGINE, params))
        ),
        limits=list(LIMITS),
    )


def _flags(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    params: EngineParams,
    limit: int,
    overrides: Mapping[str, Mapping[str, float]] | None,
    threshold: float,
) -> Flags:
    ungrouped = replace(params, group_by=())
    built = build_flag_report(
        con, subject, None, ungrouped, limit, overrides, threshold_s=threshold
    )
    return Flags.model_validate(flags_dict(built))


def _gaps(con: duckdb.DuckDBPyConnection, subject: str, params: EngineParams, limit: int) -> Gaps:
    built = build_gap_report(con, subject, None, replace(params, group_by=()), limit)
    return Gaps.model_validate(gaps_dict(built))


def _sessions(
    con: duckdb.DuckDBPyConnection,
    subject: str,
    params: EngineParams,
    threshold: float,
    limit: int,
) -> Sessions:
    built = build_session_report(con, subject, None, replace(params, group_by=()), threshold)
    by_credit = sorted(
        built.sessions, key=lambda s: (-s.credited_s.get(REFERENCE_ENGINE, 0.0), s.start)
    )
    data = sessions_dict(built, by_credit[:limit], params.tz)
    walls = sorted(session.wall_s for session in built.sessions)
    return Sessions.model_validate(
        {
            "threshold_s": data["threshold_s"],
            "count": len(walls),
            "wall_s": sum(walls),
            "length_s": _length_quantiles(walls),
            "engines": data["engines"],
            "longest": data["sessions"],
        }
    )


def _length_quantiles(ordered: list[float]) -> dict | None:
    if not ordered:
        return None
    return {"p50": _percentile(ordered, 50), "p90": _percentile(ordered, 90), "max": ordered[-1]}


def _percentile(ordered: list[float], percent: int) -> float:
    """The value `percent` of the way through a sorted list, interpolating between the two
    neighbours (the method of Excel's PERCENTILE.INC and NumPy's default). The position is kept in
    whole hundredths, so a round answer comes out round and not as 510.00000000000006."""
    hundredths = (len(ordered) - 1) * percent
    low, remainder = divmod(hundredths, 100)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * remainder / 100


def _projects(
    con: duckdb.DuckDBPyConnection, subject: str, params: EngineParams, names: tuple[str, ...]
) -> Projects:
    ungrouped = replace(params, group_by=())

    def breakdown(by: str, attribution: str) -> Breakdown:
        built = build_breakdown(con, subject, REFERENCE_ENGINE, by, attribution, ungrouped)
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
    with (
        subject_relation(con, subject) as relation,
        credit_tables(con, relation, names, ungrouped) as credits,
    ):
        engines = [
            ungrouped_report(subject, get_engine(name), ungrouped, credits[name]) for name in names
        ]
        comparisons = [
            compare_credits((get_engine(a), get_engine(b)), [credits[a], credits[b]], ungrouped)
            for a, b in combinations(names, 2)
        ]
    return Hours(
        engines=[EngineHours.model_validate(engine_dict(engine)) for engine in engines],
        comparisons=[
            Comparison.model_validate(comparison_dict(subject, comparison))
            for comparison in comparisons
        ],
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
