"""The cohort table: one row per subject (backlog T078, docs/cohort.md).

Every subject that has heartbeats is a row, in name order, including one the scope and the window
leave nothing of (zeros and NULLs, never a missing row), and a cohort of one is a table of one row.
What a subject's row holds is `subject.subject_values`; `columns.cohort_columns` says what the
columns are. Nothing here depends on the order the subjects were imported in.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

import duckdb

from heartline.cohort.columns import Column, cohort_columns
from heartline.cohort.parallel import check_workers, per_subject
from heartline.cohort.subject import Overrides, subject_values
from heartline.durations.base import EngineParams, check_zone
from heartline.features.groups import all_columns, all_features
from heartline.features.registry import Feature, fingerprint
from heartline.features.subject_labels import subject_labels
from heartline.flags.rules import all_flags, get_flag
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, check_threshold
from heartline.store.queries import subjects


@dataclass(frozen=True)
class CohortTable:
    columns: tuple[Column, ...]
    rows: tuple[tuple, ...]  # one per subject in name order, a value for each column
    params: EngineParams  # what the subjects were looked at with
    threshold_s: float  # the gap that ended a session
    feature_version: str  # the registry's fingerprint of the features the percentiles are of

    def values(self, name: str) -> list:
        """The column `name`, one value per subject."""
        index = [column.name for column in self.columns].index(name)
        return [row[index] for row in self.rows]


def build_cohort_table(
    con: duckdb.DuckDBPyConnection,
    params: EngineParams,
    features: list[Feature] | None = None,
    labels: Mapping[str, str | None] | None = None,
    threshold_s: float = DEFAULT_THRESHOLD_S,
    overrides: Overrides | None = None,
    workers: int = 1,
) -> CohortTable:
    """One row per subject with heartbeats. `features` are the ones whose median and 90th
    percentile are columns (every registered feature when None), `labels` maps subjects to
    labels (`features.subject_labels.subject_labels`; the labels in the files' headers when None)
    and `overrides` replaces the parameters of flags (`flags.thresholds`). `workers` subjects are
    read at once (`cohort.parallel`); the table is the same whatever it is.

    Raises ValueError for a time zone that does not exist, a threshold that is not positive, a
    repeated feature, a label for a subject nobody has stored, any override a flag refuses and
    `workers` below 1.
    """
    check_workers(workers)
    check_zone(params.tz)
    check_threshold(threshold_s)
    features = all_features() if features is None else features
    flags = all_flags()
    for flag_id in overrides or {}:
        get_flag(flag_id)
    for flag in flags:
        flag.settings((overrides or {}).get(flag.id))
    columns = cohort_columns(features, flags)
    stored = subjects(con)
    labelled = resolve_labels(con, labels, stored)

    def row(cursor: duckdb.DuckDBPyConnection, subject: str) -> tuple:
        values = {
            "subject": subject,
            "label": labelled.get(subject),
            **subject_values(cursor, subject, params, features, flags, threshold_s, overrides),
        }
        return tuple(values[column.name] for column in columns)

    rows = per_subject(con, stored, row, workers)
    version = fingerprint(features, all_columns())
    return CohortTable(tuple(columns), tuple(rows), params, threshold_s, version)


def combine(tables: list[CohortTable]) -> CohortTable:
    """One table of the rows of `tables`, built over the same columns (a subject each, say, from
    databases that each hold one), in subject name order. Its parameters, threshold and feature
    version are the first table's. Raises ValueError for no table at all and for columns that
    differ."""
    if not tables:
        raise ValueError("there is no table to combine")
    first = tables[0]
    if any(table.columns != first.columns for table in tables):
        raise ValueError("tables with different columns cannot be combined")
    place = [column.name for column in first.columns].index("subject")
    rows = sorted((row for table in tables for row in table.rows), key=lambda row: row[place])
    return replace(first, rows=tuple(rows))


def resolve_labels(
    con: duckdb.DuckDBPyConnection, labels: Mapping[str, str | None] | None, stored: list[str]
) -> Mapping[str, str | None]:
    """`labels` when given, refusing a subject nobody has stored (ValueError), else the labels in
    the files' headers (`features.subject_labels.subject_labels`)."""
    if labels is None:
        return subject_labels(con)
    unknown = sorted(set(labels) - set(stored))
    if unknown:
        raise ValueError(f"labels for subjects with no heartbeats: {', '.join(map(repr, unknown))}")
    return labels
