"""Running flags over a subject's heartbeats (backlog T041).

Every flag reads the same input, `flag_rows`: the heartbeats the scope and window leave, each with
`imported_at_s`, the epoch seconds of the import that brought it in. A flag's evidence is what its
SQL returns, counted in full and fetched in time order up to a limit.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.report import resolve_subject, subject_relation
from heartline.durations.scoped import scoped_rows
from heartline.flags.registry import EVIDENCE_COLUMNS, Flag
from heartline.flags.rules import all_flags, get_flag
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold, sessionize_sql

DEFAULT_LIMIT = 5


@dataclass(frozen=True)
class Evidence:
    seq: int
    start_time: float
    end_time: float
    value: float
    detail: str


@dataclass(frozen=True)
class FlagResult:
    flag: Flag
    settings: dict[str, float]  # every parameter with the value that was used
    count: int  # all the evidence, whatever the limit
    evidence: list[Evidence]  # the first ones in time order


@dataclass(frozen=True)
class FlagReport:
    subject: str
    results: list[FlagResult]
    scope: str  # what the run looked at, so a report says what its evidence is evidence of
    window: tuple[float, float] | None  # [start, end) epoch seconds, infinite on an open side
    tz: str  # the zone the report's times are shown in
    threshold_s: float  # the gap that ended a session


def flag_rows(
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    sessions: bool = False,
) -> str:
    """The input of a flag as a parenthesised SELECT: the rows of `relation` that the scope and
    window of `params` leave, and `imported_at_s`. With `sessions` each row also has the
    sessionizer's `session`, `gap_s` and `starts` at `threshold_s`.

    Raises ValueError for a scope that does not exist or a threshold that is not positive.
    """
    plain = replace(params, group_by=(), timeout_s=None)
    columns = "h.*, epoch(i.imported_at) AS imported_at_s"
    joins = "LEFT JOIN imports AS i ON i.id = h.import_id"
    if sessions:
        members = sessionize_sql(relation, plain, threshold_s)
        columns = f"m.session, m.gap_s, m.starts, {columns}"
        joins = f"JOIN ({members}) AS m ON m.seq = h.seq {joins}"
    return f"(SELECT {columns} FROM ({scoped_rows(relation, plain)}) AS h {joins})"


def build_flag_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    flag_ids: list[str] | None,
    params: EngineParams,
    limit: int = DEFAULT_LIMIT,
    overrides: Mapping[str, Mapping[str, float]] | None = None,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> FlagReport:
    """The flags of `flag_ids` (all when None) over one subject, each with its evidence.

    `overrides` maps a flag id to parameter values that replace the defaults, and `threshold_s` is
    the gap that ends a session for the flags about sessions. Raises ValueError for anything the
    user chose wrongly: a flag, a parameter, its value, the subject, the scope, the threshold.
    """
    check_threshold(threshold_s)
    overrides = overrides or {}
    for flag_id in overrides:
        get_flag(flag_id)
    flags = [get_flag(flag_id) for flag_id in dict.fromkeys(flag_ids)] if flag_ids else all_flags()
    settings = [flag.settings(overrides.get(flag.id)) for flag in flags]
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        results = [
            _evaluate(
                con, flag, flag_rows(relation, params, threshold_s, flag.sessions), used, limit
            )
            for flag, used in zip(flags, settings, strict=True)
        ]
    return FlagReport(subject, results, params.scope, params.window, params.tz, threshold_s)


def _evaluate(
    con: duckdb.DuckDBPyConnection, flag: Flag, rows: str, settings: dict[str, float], limit: int
) -> FlagResult:
    found = con.sql(flag.query(rows, settings))
    if tuple(found.columns) != EVIDENCE_COLUMNS:
        raise ValueError(f"flag {flag.id} returns {found.columns}, not {EVIDENCE_COLUMNS}")
    ((count,),) = found.aggregate("count(*)").fetchall()
    shown = found.order("start_time, seq").limit(limit)
    return FlagResult(flag, settings, count, [Evidence(*row) for row in shown.fetchall()])
