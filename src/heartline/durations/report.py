"""A subject's credited time under one engine, in total and per group (`heartline durations`).

Plain data out, so the command only has to decide how it looks. Every question is a SQL aggregate
over the engine's credit table (architecture.md section 7.1).
"""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from typing import NamedTuple

import duckdb

from heartline.durations.base import DurationEngine, EngineParams, server_integer, timeout_of
from heartline.durations.compare import Comparison, compare
from heartline.durations.registry import get_engine
from heartline.durations.scoped import quote_identifier
from heartline.store.queries import resolve_subject

VIEW = "heartline_subject"
CREDITS_PREFIX = "heartline_credits_"
KEPT_CREDIT_COLUMNS = ("seq", "gap_s", "credit_s", "outcome")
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
    return _report(subject, engine, params, total, groups)


def ungrouped_report(
    subject: str, engine: DurationEngine, params: EngineParams, credits: duckdb.DuckDBPyRelation
) -> Report:
    """`build_report` with no `group_by`, from `engine`'s credit table that is built already
    (`credit_tables`), for a caller that reads the same table more than once (T076a)."""
    return _report(subject, engine, params, _total(credits), [])


def _report(
    subject: str,
    engine: DurationEngine,
    params: EngineParams,
    total: Total,
    groups: list[tuple[tuple, Total]],
) -> Report:
    return Report(
        subject,
        engine.name,
        engine.fidelity,
        engine.description,
        engine.grouping,
        timeout_of(engine, params),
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


@contextmanager
def subject_relation(
    con: duckdb.DuckDBPyConnection, subject: str, shift_s: float = 0.0
) -> Iterator[str]:
    """A temporary view of one subject's heartbeats, which works on a read-only connection. With
    `shift_s` every `time` and `created_at` is moved by that many seconds, for asking what a table
    would be later: moving both keeps `created_at - time`, which a feature reads (T104)."""
    literal = "'" + subject.replace("'", "''") + "'"
    seconds = repr(float(shift_s))
    moved = (
        f'* REPLACE ("time" + {seconds} AS "time", created_at + {seconds} AS created_at)'
        if shift_s
        else "*"
    )
    con.execute(
        f"CREATE OR REPLACE TEMP VIEW {VIEW} AS SELECT {moved} FROM heartbeats "
        f"WHERE subject = {literal}"
    )
    try:
        yield VIEW
    finally:
        con.execute(f"DROP VIEW IF EXISTS {VIEW}")


@contextmanager
def temp_table(con: duckdb.DuckDBPyConnection, name: str, query: str) -> Iterator[str]:
    """A temporary table `name` holding the rows of `query`, dropped when the block ends.

    A caller that reads the same rows more than once pays for the query once. Unlike a view the
    rows are stored, and DuckDB writes them to its temporary folder when they are past the memory
    limit. A table of the same name is replaced, so blocks of one name must not be nested.
    """
    table = quote_identifier(name)
    con.execute(f"CREATE OR REPLACE TEMP TABLE {table} AS {query}")
    try:
        yield name
    finally:
        con.execute(f"DROP TABLE IF EXISTS {table}")


@contextmanager
def credit_tables(
    con: duckdb.DuckDBPyConnection, relation: str, names: list[str], params: EngineParams
) -> Iterator[dict[str, duckdb.DuckDBPyRelation]]:
    """Each named engine's credit table of `relation`, computed once into a temporary table that
    is dropped when the block ends (T076a). Only the columns a total and a comparison read are
    kept (`seq`, `gap_s`, `credit_s`, `outcome`), so a table is narrow. `params` has no
    `group_by`."""
    with ExitStack() as stack:
        tables = {}
        for name in names:
            credits = get_engine(name).credits(con, relation, params)
            query = credits.project(", ".join(KEPT_CREDIT_COLUMNS)).sql_query()
            tables[name] = con.table(
                stack.enter_context(temp_table(con, f"{CREDITS_PREFIX}{name}", query))
            )
        yield tables


def _total(credits: duckdb.DuckDBPyRelation) -> Total:
    return Total(*credits.aggregate(f"{TOTALS}, {LOST}").fetchall()[0])


def _groups(
    credits: duckdb.DuckDBPyRelation, columns: tuple[str, ...]
) -> list[tuple[tuple, Total]]:
    keys = ", ".join(quote_identifier(column) for column in columns)
    rows = credits.aggregate(f"{keys}, {TOTALS}, {LOST}", keys).order(f"credited_s DESC, {keys}")
    return [(tuple(row[: len(columns)]), Total(*row[len(columns) :])) for row in rows.fetchall()]


def as_dict(report: Report) -> dict:
    """The JSON of `heartline durations --json`, and the `hours` of a reviewer's report."""
    return {
        "subject": report.subject,
        "engine": report.engine,
        "fidelity": report.fidelity,
        "description": report.description,
        "timeout_s": report.timeout_s,
        "total": total_dict(report.total),
        "group_by": list(report.group_by),
        "tz": report.tz,
        "groups": [
            {"group": dict(zip(report.group_by, values, strict=True)), **total_dict(total)}
            for values, total in report.groups
        ],
    }


def total_dict(total: Total) -> dict:
    return {
        "heartbeats": total.heartbeats,
        "credited_s": total.credited_s,
        "server_s": total.server_s,
        "lost_s": total.lost_s,
    }
