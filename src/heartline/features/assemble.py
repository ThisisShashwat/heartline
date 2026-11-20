"""Evaluating features: one row per session (backlog T035, architecture.md section 10).

A feature is an aggregate over the rows of one session, so every feature of every group is
computed in one pass over `feature_rows`, which has one row per heartbeat and these columns:

- `session`, `gap_s` (the gap to the heartbeat before, NULL for the first one in the data) and
  `starts` (whether the heartbeat begins a session), from `sessions.sessionize`;
- every column of the stored heartbeat (`seq`, `time`, `entity`, `project`, ...);
- `credit_<engine>` for every registered engine (`registry.credit_column`): the credit of the gap
  into the heartbeat, 0 where the engine has no row for it. A session's credit is the sum over the
  rows that do not start it, the same rule `sessions.metrics` uses;
- `local_time`: the wall clock of the heartbeat in the zone `params.tz` (a TIMESTAMP with no zone);
- the `InputColumn`s of the groups (`groups.all_columns`), computed last so that they can look at
  any of the columns above.

The params give the scope, the window and the zone, which decides what local time means. A timeout
in them is ignored and every engine is credited at its own default, so that a feature means one
thing wherever it was computed.
"""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace

import duckdb

from heartline import __version__
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.durations.report import temp_table
from heartline.durations.scoped import quote_identifier, text
from heartline.features.groups import all_columns
from heartline.features.registry import Feature, check_unique, credit_column, fingerprint
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, sessionize

SLICE_HEARTBEATS = 500_000  # about how many heartbeats `chunked_feature_table` computes at once
ROWS_TABLE = "heartline_feature_rows"
TIMELINE_STORED = ("seq", "time")  # the stored columns `_timeline` has itself
RESULT_TABLE = "heartline_feature_table"

# The columns `feature_table` puts in front of the features. None of them is a feature: a model
# must not be trained on them (architecture.md section 10, leakage guards).
META_COLUMNS = (
    "subject",
    "session_id",
    "start_time",
    "end_time",
    "feature_version",
    "heartline_version",
)


def feature_rows(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    sessions: tuple[int, int] | None = None,
) -> duckdb.DuckDBPyRelation:
    """The input of every feature: a row per heartbeat in `relation`, a table or view of one
    subject's heartbeats, with the columns listed in the module docstring. `sessions` keeps only
    the sessions numbered from the first to the last, both included, before the windows of the
    input columns look at the rows: a window does not push a filter on its output down, and one
    session of 10 million heartbeats cost as much as all of them. Raises ValueError for a zone that
    does not exist."""
    check_zone(params.tz)
    rows = _stored_rows(con, relation, replace(params, group_by=(), timeout_s=None), threshold_s)
    return _with_inputs(_within(rows, sessions), params)


def _stored_rows(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    plain: EngineParams,
    threshold_s: float,
    only: list[str] | None = None,
) -> duckdb.DuckDBPyRelation:
    """A row per heartbeat with `session`, `gap_s`, `starts`, the stored columns (those in `only`,
    all when None) and each engine's credit: the columns of `feature_rows` before the ones that
    look at the neighbours."""
    members = sessionize(con, relation, plain, threshold_s).set_alias("m")
    stored = con.sql(f"SELECT * FROM {quote_identifier(relation)}").set_alias("h")
    kept = "h.*" if only is None else ", ".join(f"h.{quote_identifier(c)}" for c in only)
    rows = members.join(stored, "m.seq = h.seq").project(f"m.session, m.gap_s, m.starts, {kept}")
    return _credited(con, relation, plain, rows)


def _credited(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    plain: EngineParams,
    rows: duckdb.DuckDBPyRelation,
) -> duckdb.DuckDBPyRelation:
    """`rows` (which have a `seq`) with each engine's `credit_<engine>` joined on."""
    for engine in ENGINES.values():
        column = credit_column(engine.name)
        credit = engine.credits(con, relation, plain).project(
            f"seq AS credit_seq, credit_s AS {column}"
        )
        joined = rows.join(credit, "seq = credit_seq", how="left")
        rows = joined.project(
            f"* EXCLUDE (credit_seq, {column}), coalesce({column}, 0.0) AS {column}"
        )
    return rows


def _timeline(
    con: duckdb.DuckDBPyConnection, relation: str, plain: EngineParams, threshold_s: float
) -> duckdb.DuckDBPyRelation:
    """A row per heartbeat with only the numbers that cannot be cut by session: `seq`, `time`,
    `session`, `gap_s`, `starts` and each engine's credit. No stored column is in it, so it is
    narrow, and `_with_stored` adds the others to the part of it one slice reads (T076a)."""
    members = sessionize(con, relation, plain, threshold_s)
    return _credited(con, relation, plain, members)


def _with_stored(
    rows: duckdb.DuckDBPyRelation, stored: duckdb.DuckDBPyRelation, named: list[str]
) -> duckdb.DuckDBPyRelation:
    """The rows of `_timeline` with the stored columns in `named` (except the two it has) joined
    on by `seq`: the columns `_stored_rows` gives, in another order."""
    others = ", ".join(f"h.{quote_identifier(c)}" for c in named if c not in TIMELINE_STORED)
    joined = rows.set_alias("m").join(stored.set_alias("h"), "m.seq = h.seq")
    return joined.project(f"m.*, {others}" if others else "m.*")


def _within(
    rows: duckdb.DuckDBPyRelation, sessions: tuple[int, int] | None
) -> duckdb.DuckDBPyRelation:
    if sessions is None:
        return rows
    first, last = (int(number) for number in sessions)
    return rows.filter(f"session BETWEEN {first} AND {last}")


def _with_inputs(rows: duckdb.DuckDBPyRelation, params: EngineParams) -> duckdb.DuckDBPyRelation:
    """`rows` with `local_time` and the `InputColumn`s of the groups."""
    local = f"to_timestamp(time) AT TIME ZONE {text(params.tz)} AS local_time"
    columns = ", ".join(f"{column.sql} AS {column.name}" for column in all_columns())
    return rows.project(f"*, {local}").project(f"*, {columns}")


def session_features(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    features: list[Feature],
    threshold_s: float = DEFAULT_THRESHOLD_S,
    sessions: tuple[int, int] | None = None,
) -> duckdb.DuckDBPyRelation:
    """One row per session, in time order: `session` (from 0) and a column for each feature, cast
    to its dtype. The relation is lazy, so fetch it while `relation` (usually a temporary view,
    `durations.report.subject_relation`) still exists. `sessions` is the first and last session
    wanted (`feature_rows`); the numbers are those of the whole subject.

    Raises ValueError for a repeated feature name, a threshold that is not positive or a scope that
    does not exist.
    """
    return (
        feature_rows(con, relation, params, threshold_s, sessions)
        .aggregate(f"session, {_columns(features)}", "session")
        .order("session")
    )


def feature_table(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    threshold_s: float = DEFAULT_THRESHOLD_S,
    sessions: tuple[int, int] | None = None,
) -> duckdb.DuckDBPyRelation:
    """`META_COLUMNS` and then a column for each feature, one row per session in time order.

    `session_id` is the session's number within the subject, from 0, and `start_time` and
    `end_time` its first and last heartbeat in epoch seconds. `feature_version` is the registry's
    `fingerprint` and `heartline_version` the package's. Lazy, like `session_features`: one query
    over every heartbeat at once, which `chunked_feature_table` computes in slices when there are
    too many for that.
    """
    check_zone(params.tz)
    plain = replace(params, group_by=(), timeout_s=None)
    rows = _within(_stored_rows(con, relation, plain, threshold_s), sessions)
    return _table(rows, subject, params, features)


def _table(
    rows: duckdb.DuckDBPyRelation, subject: str, params: EngineParams, features: list[Feature]
) -> duckdb.DuckDBPyRelation:
    """The rows of `feature_table` for the whole sessions in `rows` (from `_stored_rows`)."""
    identity = (
        f"{text(subject)} AS subject, session AS session_id, "
        "min(time) AS start_time, max(time) AS end_time, "
        f"{text(fingerprint(features, all_columns()))} AS feature_version, "
        f"{text(__version__)} AS heartline_version"
    )
    return (
        _with_inputs(rows, params)
        .aggregate(f"{identity}, {_columns(features)}", "session")
        .order("session_id")
    )


@contextmanager
def chunked_feature_table(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> Iterator[duckdb.DuckDBPyRelation]:
    """The rows of `feature_table`, in the same order, computed a slice of whole sessions at a time
    into a temporary table that is dropped when the block ends (T076).

    A feature is an aggregate over one session, and every window of the input columns stays inside
    one, so a slice gives the rows `feature_table` gives for its sessions. What cannot be cut by
    session is built once, into a temporary table: `_timeline`, the sessionizer's columns and each
    engine's credit, all numbers. Each slice of about `SLICE_HEARTBEATS` heartbeats then joins on
    the stored columns the features name (the heartbeats are read for them a slice at a time) and
    sorts and windows only its own, so the memory follows the slice and not the subject. One query
    over 10 million heartbeats ran out of memory after five minutes (T076); a timeline that also
    held the stored columns needed 3 to 4 GB; this one finishes inside 1 GB (T076a).
    """
    check_zone(params.tz)
    plain = replace(params, group_by=(), timeout_s=None)
    named = _columns_named(features, con.table(relation).columns)
    stored = con.sql(f"SELECT * FROM {quote_identifier(relation)}")
    with temp_table(
        con, ROWS_TABLE, _timeline(con, relation, plain, threshold_s).sql_query()
    ) as name:
        rows = con.table(name)

        def table_of(part: duckdb.DuckDBPyRelation) -> duckdb.DuckDBPyRelation:
            return _table(_with_stored(part, stored, named), subject, params, features)

        with temp_table(con, RESULT_TABLE, table_of(rows.filter("false")).sql_query()) as result:
            for first, last in _slices(con, name, SLICE_HEARTBEATS):
                part = table_of(_within(rows, (first, last)))
                con.execute(f"INSERT INTO {quote_identifier(result)} {part.sql_query()}")
            yield con.table(result).order("session_id")


def _columns_named(features: list[Feature], stored: list[str]) -> list[str]:
    """The columns in `stored`, in their order, that the SQL of any feature or input column has as
    a word, and `seq` and `time`, which the credits and the sessions are made of. A column named
    only in a comment is kept too: a column that is needed and missed is a binder error, never a
    wrong answer."""
    sql = " ".join([*(feature.sql for feature in features), *(c.sql for c in all_columns())])
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", sql))
    return [column for column in stored if column in words or column in ("seq", "time")]


def _slices(con: duckdb.DuckDBPyConnection, rows: str, size: int) -> list[tuple[int, int]]:
    """Ranges of consecutive sessions, first and last, each holding about `size` heartbeats: a
    session that is larger than that is a slice of its own."""
    sql = f"""
        SELECT min(session), max(session)
        FROM (
            SELECT session, (sum(n) OVER (ORDER BY session) - n) // {int(size)} AS slice
            FROM (SELECT session, count(*) AS n FROM {quote_identifier(rows)} GROUP BY session)
        )
        GROUP BY slice
        ORDER BY min(session)
    """
    return [(first, last) for first, last in con.sql(sql).fetchall()]


def _columns(features: list[Feature]) -> str:
    check_unique(features)
    return ", ".join(f"CAST({f.sql} AS {f.dtype}) AS {f.name}" for f in features)
