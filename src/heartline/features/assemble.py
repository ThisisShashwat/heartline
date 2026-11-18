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

from heartline import __version__
from heartline.durations.base import EngineParams, check_zone
from heartline.durations.registry import ENGINES
from heartline.durations.scoped import quote_identifier, text
from heartline.features.groups import all_columns
from heartline.features.registry import Feature, check_unique, credit_column, fingerprint
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, sessionize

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
    return (
        feature_rows(con, relation, params, threshold_s)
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
) -> duckdb.DuckDBPyRelation:
    """`META_COLUMNS` and then a column for each feature, one row per session in time order.

    `session_id` is the session's number within the subject, from 0, and `start_time` and
    `end_time` its first and last heartbeat in epoch seconds. `feature_version` is the registry's
    `fingerprint` and `heartline_version` the package's. Lazy, like `session_features`.
    """
    identity = (
        f"{text(subject)} AS subject, session AS session_id, "
        "min(time) AS start_time, max(time) AS end_time, "
        f"{text(fingerprint(features, all_columns()))} AS feature_version, "
        f"{text(__version__)} AS heartline_version"
    )
    return (
        feature_rows(con, relation, params, threshold_s)
        .aggregate(f"{identity}, {_columns(features)}", "session")
        .order("session_id")
    )


def _columns(features: list[Feature]) -> str:
    check_unique(features)
    return ", ".join(f"CAST({f.sql} AS {f.dtype}) AS {f.name}" for f in features)
