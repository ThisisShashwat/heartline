"""Sessions: maximal runs of heartbeats whose consecutive gaps are at most a threshold.

`sessionize` numbers every heartbeat's session and `sessions` gives each session's span. Both are
queries over a subject's heartbeats, narrowed by the scope and the window of `EngineParams` the way
the duration engines narrow them, so the same params give the same heartbeats to a session and to
its credit table (T024). Only `scope` and `window` are read. The threshold is its own argument
because it is not a timeout: an engine's timeout decides what a gap earns, the threshold decides
where one stint of work ends and the next begins (decisions.md says why 15 minutes).
"""

import math
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.report import temp_table
from heartline.durations.scoped import double, scoped_rows

DEFAULT_THRESHOLD_S = 900.0
SESSIONIZED = "heartline_sessionized"


def sessionize_sql(
    relation: str, params: EngineParams, threshold_s: float = DEFAULT_THRESHOLD_S
) -> str:
    """The query behind `sessionize`, for a caller that builds a larger query around it.

    Raises ValueError for a threshold that is not a positive number or a scope that does not exist.
    """
    check_threshold(threshold_s)
    template = files("heartline.sessions").joinpath("sql/sessionize.sql").read_text("utf-8")
    return template.format(scoped=scoped_rows(relation, params), threshold=double(threshold_s))


def sessionize(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> duckdb.DuckDBPyRelation:
    """One row per heartbeat, in time order: `seq`, `time`, `gap_s` to the one before it (NULL for
    the first), `starts` (whether it begins a session) and `session`, numbered from 0. A gap of
    exactly `threshold_s` stays in the session.
    """
    return con.sql(sessionize_sql(relation, params, threshold_s))


@contextmanager
def sessionized(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> Iterator[str]:
    """The name of a temporary table with `sessionize`'s rows, for a caller that reads them more
    than once: the heartbeats are sorted and numbered once and not at every read (T050a). The
    table is dropped when the block ends, and a block must not be nested in another."""
    with temp_table(con, SESSIONIZED, sessionize_sql(relation, params, threshold_s)) as table:
        yield table


def sessions(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    params: EngineParams,
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> duckdb.DuckDBPyRelation:
    """One row per session, in time order: `session`, `start_time`, `end_time` and `heartbeats`."""
    members = sessionize(con, relation, params, threshold_s)
    spans = "session, min(time) AS start_time, max(time) AS end_time, count(*) AS heartbeats"
    return members.aggregate(spans, "session").order("session")


def check_threshold(threshold_s: float) -> None:
    if not (0 < threshold_s < math.inf):
        raise ValueError(f"the session threshold must be a positive number, got {threshold_s!r}")
