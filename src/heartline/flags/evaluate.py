"""Running flags over a subject's heartbeats (backlog T041).

Every flag reads the same input, `flag_rows`: the heartbeats the scope and window leave, each with
`imported_at_s`, the epoch seconds of the import that brought it in. A flag's evidence is what its
SQL returns, counted in full and fetched in time order up to a limit.
"""

import re
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace

import duckdb

from heartline.durations.base import EngineParams, check_zone
from heartline.durations.report import resolve_subject, subject_relation, temp_table
from heartline.durations.scoped import quote_identifier, scoped_rows, text
from heartline.flags.registry import EVIDENCE_COLUMNS, Flag
from heartline.flags.rules import all_flags, get_flag
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold, sessionize_sql

DEFAULT_LIMIT = 5
SHARED_ROWS = "heartline_flag_rows"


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
    # [first, last] epoch seconds, both included: only evidence that starts inside it is counted
    # and shown. None is all of it.
    span: tuple[float, float] | None = None


def flag_rows(
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    sessions: bool = False,
    stored: Collection[str] | None = None,
    local_time: bool = False,
) -> str:
    """The input of a flag as a parenthesised SELECT: the rows of `relation` that the scope and
    window of `params` leave, and `imported_at_s`. With `sessions` each row also has the
    sessionizer's `session`, `gap_s` and `starts` at `threshold_s`. With `local_time` it has the
    wall clock of the row in the zone `params.tz`. `stored` names the stored columns to keep, all
    of them when None.

    Raises ValueError for a scope that does not exist, a threshold that is not positive or, with
    `local_time`, a zone that does not exist.
    """
    plain = replace(params, group_by=(), timeout_s=None)
    kept = "h.*" if stored is None else ", ".join(f"h.{quote_identifier(c)}" for c in stored)
    columns = f"{kept}, epoch(i.imported_at) AS imported_at_s"
    if local_time:
        check_zone(params.tz)
        columns += f', to_timestamp(h."time") AT TIME ZONE {text(params.tz)} AS local_time'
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
    span: tuple[float, float] | None = None,
) -> FlagReport:
    """The flags of `flag_ids` (all when None) over one subject, each with its evidence.

    `overrides` maps a flag id to parameter values that replace the defaults, and `threshold_s` is
    the gap that ends a session for the flags about sessions. `span` narrows what is reported and
    not what is judged: every flag is still evaluated over all the heartbeats the window leaves
    (a flag such as `whole_second_times` judges a source by its share over all of them), and only
    the evidence that starts inside `span` is counted and shown. Raises ValueError for anything
    the user chose wrongly: a flag, a parameter, its value, the subject, the scope, the threshold.
    """
    check_threshold(threshold_s)
    overrides = overrides or {}
    for flag_id in overrides:
        get_flag(flag_id)
    flags = [get_flag(flag_id) for flag_id in dict.fromkeys(flag_ids)] if flag_ids else all_flags()
    settings = [flag.settings(overrides.get(flag.id)) for flag in flags]
    subject = resolve_subject(con, subject)
    with (
        subject_relation(con, subject) as relation,
        flag_evidence(con, relation, flags, settings, params, threshold_s) as found,
    ):
        results = [
            _summarise(flag, used, evidence, limit, span)
            for flag, used, evidence in zip(flags, settings, found, strict=True)
        ]
    return FlagReport(subject, results, params.scope, params.window, params.tz, threshold_s, span)


@contextmanager
def flag_evidence(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    flags: list[Flag],
    settings: list[dict[str, float]],
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> Iterator[list[duckdb.DuckDBPyRelation]]:
    """Each flag's evidence as a lazy relation with `EVIDENCE_COLUMNS`, in the order of `flags`
    (`settings[i]` is `flags[i].settings(...)`), over `relation`, a view of one subject's
    heartbeats (`durations.report.subject_relation`). Nothing is fetched, so a caller can count or
    join the evidence in SQL instead of holding every row. Read the relations while the block is
    open: flags that share a table of rows drop it when it ends. Raises ValueError for a flag whose
    SQL returns other columns."""
    check_threshold(threshold_s)
    with _inputs(con, relation, flags, params, threshold_s) as rows_of:
        yield [
            _found(con, flag, rows_of(flag), used)
            for flag, used in zip(flags, settings, strict=True)
        ]


@contextmanager
def _inputs(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    flags: list[Flag],
    params: EngineParams,
    threshold_s: float,
) -> Iterator[Callable[[Flag], str]]:
    """A function from a flag to the rows it reads.

    A lone flag reads straight from the heartbeats. Several flags, one of them about sessions, read
    one temporary table made once, with the sessionizer's columns that a flag which does not need
    them ignores: each session flag used to sessionize the whole subject again, 11 to 20 s each at
    10 million heartbeats (T076). The table keeps only the stored columns that a flag's SQL names:
    all 36 of them took 5 GB to build at 10 million heartbeats, and the flags name 10.
    """
    if len(flags) < 2 or not any(flag.sessions for flag in flags):
        yield lambda flag: flag_rows(
            relation, params, threshold_s, flag.sessions, local_time=flag.local_time
        )
        return
    named = stored_columns_named(flags, con.table(relation).columns)
    rows = flag_rows(
        relation, params, threshold_s, True, named, any(flag.local_time for flag in flags)
    )
    with temp_table(con, SHARED_ROWS, rows) as table:
        yield lambda flag: quote_identifier(table)


def stored_columns_named(flags: list[Flag], stored: list[str]) -> list[str]:
    """The columns in `stored`, in their order, that the SQL of any of `flags` has as a word, and
    `seq` and `time`, which every piece of evidence is made of. A column named only in a comment is
    kept too: a column that a flag needs and this misses is a binder error, never a wrong answer."""
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", " ".join(flag.sql for flag in flags)))
    return [column for column in stored if column in words or column in ("seq", "time")]


def _found(
    con: duckdb.DuckDBPyConnection, flag: Flag, rows: str, settings: dict[str, float]
) -> duckdb.DuckDBPyRelation:
    found = con.sql(flag.query(rows, settings))
    if tuple(found.columns) != EVIDENCE_COLUMNS:
        raise ValueError(f"flag {flag.id} returns {found.columns}, not {EVIDENCE_COLUMNS}")
    return found


def _summarise(
    flag: Flag,
    settings: dict[str, float],
    found: duckdb.DuckDBPyRelation,
    limit: int,
    span: tuple[float, float] | None,
) -> FlagResult:
    if span is not None:
        found = found.filter(f"start_time >= {span[0]!r} AND start_time <= {span[1]!r}")
    ((count,),) = found.aggregate("count(*)").fetchall()
    shown = found.order("start_time, seq").limit(limit)
    return FlagResult(flag, settings, count, [Evidence(*row) for row in shown.fetchall()])
