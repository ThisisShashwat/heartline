"""Labelling sessions with the run they belong to (backlog T040, architecture.md section 10).

A run owns a window of time, and the features of a run are the features of the heartbeats inside
its window, sessionized there: a session never crosses from one run into the next. Workers are
launched one after another, so evaluating the whole subject at once would join back-to-back runs
into a single long session with no one label. The cost is that `session_id` counts from 0 inside
each run, and a session is identified by `run_id` and `session_id` together.

`RunWindow` is plain data. The layer that knows about runs (`transcripts.runs`) is a sibling of this
package and is not imported here; the command that exports builds the windows from it.

The label columns are not features. `run_id` identifies the run and a model that sees it learns the
run, not the behaviour, so a train and test split is by run (`split.split_runs`).
"""

from dataclasses import dataclass, replace
from functools import reduce

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.scoped import quote_identifier, text
from heartline.features.assemble import META_COLUMNS, feature_table
from heartline.features.registry import Feature
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S

LABEL_COLUMNS = ("run_id", "label", "wakatime_cli")


@dataclass(frozen=True)
class RunWindow:
    run_id: str
    label: str | None  # what kind of run it was (`autonomous`)
    wakatime_cli: str | None  # the heartbeat signature depends on this version
    start: float  # epoch seconds, included
    end: float  # epoch seconds, not included; `inf` for a run that is still open


def labelled_table(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    subject: str,
    params: EngineParams,
    features: list[Feature],
    windows: list[RunWindow],
    threshold_s: float = DEFAULT_THRESHOLD_S,
) -> duckdb.DuckDBPyRelation:
    """`feature_table` computed inside each run's window, with `LABEL_COLUMNS` after the identity
    columns, ordered by time. A window with no heartbeats gives no rows, and `params.window`, when
    set, narrows every run's window. Lazy, like `feature_table`.

    Raises ValueError for no windows at all or when nothing is left of every window.
    """
    if not windows:
        raise ValueError("no runs to label with: run `heartline runs load runs.jsonl` first")
    tables = []
    for run in windows:
        span = _within(run, params.window)
        if span is not None:
            inside = replace(params, window=span)
            table = feature_table(con, relation, subject, inside, features, threshold_s)
            tables.append(_labelled(table, run, features))
    if not tables:
        raise ValueError("the --since and --until window leaves no run to label")
    return reduce(duckdb.DuckDBPyRelation.union, tables).order("start_time, run_id, session_id")


def _within(run: RunWindow, window: tuple[float, float] | None) -> tuple[float, float] | None:
    """The part of the run's window inside `window`, or None when nothing is left."""
    start, end = run.start, run.end
    if window is not None:
        start, end = max(start, window[0]), min(end, window[1])
    return (start, end) if start < end else None


def _labelled(
    table: duckdb.DuckDBPyRelation, run: RunWindow, features: list[Feature]
) -> duckdb.DuckDBPyRelation:
    """`table` with the run's label columns between the identity columns and the features."""
    values = [run.run_id, run.label, run.wakatime_cli]
    labels = [f"{_literal(v)} AS {name}" for name, v in zip(LABEL_COLUMNS, values, strict=True)]
    names = [quote_identifier(name) for name in (*META_COLUMNS, *(f.name for f in features))]
    head, rest = names[: len(META_COLUMNS)], names[len(META_COLUMNS) :]
    return table.project(", ".join([*head, *labels, *rest]))


def _literal(value: str | None) -> str:
    return "NULL" if value is None else text(value)
