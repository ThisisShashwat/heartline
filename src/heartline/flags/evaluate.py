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


def flag_rows(relation: str, params: EngineParams) -> str:
    """The input of every flag as a parenthesised SELECT: the rows of `relation` that the scope and
    window of `params` leave, and `imported_at_s`."""
    scoped = scoped_rows(relation, replace(params, group_by=(), timeout_s=None))
    return (
        f"(SELECT h.*, epoch(i.imported_at) AS imported_at_s FROM ({scoped}) AS h "
        "LEFT JOIN imports AS i ON i.id = h.import_id)"
    )


def build_flag_report(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    flag_ids: list[str] | None,
    params: EngineParams,
    limit: int = DEFAULT_LIMIT,
    overrides: Mapping[str, Mapping[str, float]] | None = None,
) -> FlagReport:
    """The flags of `flag_ids` (all when None) over one subject, each with its evidence.

    `overrides` maps a flag id to parameter values that replace the defaults. Raises ValueError for
    anything the user chose wrongly: a flag, a parameter, its value, the subject, the scope.
    """
    overrides = overrides or {}
    for flag_id in overrides:
        get_flag(flag_id)
    flags = [get_flag(flag_id) for flag_id in dict.fromkeys(flag_ids)] if flag_ids else all_flags()
    settings = [flag.settings(overrides.get(flag.id)) for flag in flags]
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        rows = flag_rows(relation, params)
        results = [
            _evaluate(con, flag, rows, used, limit)
            for flag, used in zip(flags, settings, strict=True)
        ]
    return FlagReport(subject, results)


def _evaluate(
    con: duckdb.DuckDBPyConnection, flag: Flag, rows: str, settings: dict[str, float], limit: int
) -> FlagResult:
    found = con.sql(flag.query(rows, settings))
    if tuple(found.columns) != EVIDENCE_COLUMNS:
        raise ValueError(f"flag {flag.id} returns {found.columns}, not {EVIDENCE_COLUMNS}")
    ((count,),) = found.aggregate("count(*)").fetchall()
    shown = found.order("start_time, seq").limit(limit)
    return FlagResult(flag, settings, count, [Evidence(*row) for row in shown.fetchall()])
