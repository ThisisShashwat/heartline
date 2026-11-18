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

from dataclasses import replace

import duckdb

from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.durations.scoped import quote_identifier, text
from heartline.features.groups import all_columns
from heartline.features.registry import Feature, check_unique, credit_column
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, sessionize


def feature_rows(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> duckdb.DuckDBPyRelation:
    """The input of every feature: a row per heartbeat in `relation`, a table or view of one
    subject's heartbeats, with the columns listed in the module docstring. Raises ValueError for
    a zone that does not exist."""
    check_zone(params.tz)
    plain = replace(params, group_by=(), timeout_s=None)
    members = sessionize(con, relation, plain, threshold_s).set_alias("m")
    stored = con.sql(f"SELECT * FROM {quote_identifier(relation)}").set_alias("h")
    rows = members.join(stored, "m.seq = h.seq").project("m.session, m.gap_s, m.starts, h.*")
    for engine in ENGINES.values():
        column = credit_column(engine.name)
        credit = engine.credits(con, relation, plain).project(
            f"seq AS credit_seq, credit_s AS {column}"
        )
        joined = rows.join(credit, "seq = credit_seq", how="left")
        rows = joined.project(
            f"* EXCLUDE (credit_seq, {column}), coalesce({column}, 0.0) AS {column}"
        )
    local = f"to_timestamp(time) AT TIME ZONE {text(params.tz)} AS local_time"
    columns = ", ".join(f"{column.sql} AS {column.name}" for column in all_columns())
    return rows.project(f"*, {local}").project(f"*, {columns}")


def session_features(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    features: list[Feature],
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> duckdb.DuckDBPyRelation:
    """One row per session, in time order: `session` (from 0) and a column for each feature, cast
    to its dtype. The relation is lazy, so fetch it while `relation` (usually a temporary view,
    `durations.report.subject_relation`) still exists.

    Raises ValueError for a repeated feature name, a threshold that is not positive or a scope that
    does not exist.
    """
    check_unique(features)
    columns = ", ".join(f"CAST({f.sql} AS {f.dtype}) AS {f.name}" for f in features)
    return (
        feature_rows(con, relation, params, threshold_s)
        .aggregate(f"session, {columns}", "session")
        .order("session")
    )
