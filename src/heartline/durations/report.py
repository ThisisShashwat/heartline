"""A subject's credited time under one engine, in total and per group (`heartline durations`).

Plain data out, so the command only has to decide how it looks. Every question is a SQL aggregate
over the engine's credit table (architecture.md section 7.1).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import NamedTuple

import duckdb

from heartline.durations.base import EngineParams, server_integer, timeout_of
from heartline.durations.compare import Comparison, compare
from heartline.durations.registry import get_engine
from heartline.durations.scoped import quote_identifier
from heartline.store import queries

VIEW = "heartline_subject"
TOTALS = "count(*) AS heartbeats, coalesce(sum(credit_s), 0.0) AS credited_s"
LOST = "coalesce(sum(gap_s - credit_s), 0.0) AS lost_s"


class Total(NamedTuple):
    heartbeats: int
    credited_s: float  # the float sum of the credit table
    lost_s: float  # seconds of gaps the engine did not credit: capped, dropped or split

    @property
    def server_s(self) -> int:
        """What a server reports for the credited seconds (architecture.md section 7.3)."""
        return server_integer(self.credited_s)


class Report(NamedTuple):
    subject: str
    engine: str
    fidelity: str
    description: str
    grouping: str  # what `group_by` means for this engine
    timeout_s: float
    total: Total  # ungrouped, whatever `group_by` says
    group_by: tuple[str, ...]
    tz: str  # the zone of a `day` group
    groups: list[tuple[tuple, Total]]  # the group values and totals, most credited first


def build_report(
    con: duckdb.DuckDBPyConnection, subject: str | None, engine_name: str, params: EngineParams
) -> Report:
    """Raises ValueError for anything the user chose wrongly: engine, parameters, subject."""
    engine = get_engine(engine_name)
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        total = _total(engine.credits(con, relation, replace(params, group_by=())))
        grouped = engine.credits(con, relation, params) if params.group_by else None
        groups = [] if grouped is None else _groups(grouped, params.group_by)
    timeout = timeout_of(engine, params)
    return Report(
        subject,
        engine.name,
        engine.fidelity,
        engine.description,
        engine.grouping,
        timeout,
        total,
        params.group_by,
        params.tz,
        groups,
    )


def build_comparison(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    name_a: str,
    name_b: str,
    params: EngineParams,
) -> tuple[str, Comparison]:
    """The subject used and how two engines credit its heartbeats, pair by pair."""
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        return subject, compare(con, relation, name_a, name_b, params)


def resolve_subject(con: duckdb.DuckDBPyConnection, subject: str | None) -> str:
    """The subject asked for, or the only one stored. Engines need one subject's heartbeats."""
    found = queries.subjects(con)
    if subject is None:
        if len(found) == 1:
            return found[0]
        detail = "no heartbeats are stored" if not found else f"found {', '.join(found)}"
        raise ValueError(f"pass --subject: {detail}")
    if subject not in found:
        raise ValueError(f"no heartbeats for subject {subject!r} (found: {', '.join(found)})")
    return subject


@contextmanager
def subject_relation(con: duckdb.DuckDBPyConnection, subject: str) -> Iterator[str]:
    """A temporary view of one subject's heartbeats, which works on a read-only connection."""
    literal = "'" + subject.replace("'", "''") + "'"
    con.execute(
        f"CREATE OR REPLACE TEMP VIEW {VIEW} AS SELECT * FROM heartbeats WHERE subject = {literal}"
    )
    try:
        yield VIEW
    finally:
        con.execute(f"DROP VIEW IF EXISTS {VIEW}")


def _total(credits: duckdb.DuckDBPyRelation) -> Total:
    return Total(*credits.aggregate(f"{TOTALS}, {LOST}").fetchall()[0])


def _groups(
    credits: duckdb.DuckDBPyRelation, columns: tuple[str, ...]
) -> list[tuple[tuple, Total]]:
    keys = ", ".join(quote_identifier(column) for column in columns)
    rows = credits.aggregate(f"{keys}, {TOTALS}, {LOST}", keys).order(f"credited_s DESC, {keys}")
    return [(tuple(row[: len(columns)]), Total(*row[len(columns) :])) for row in rows.fetchall()]
