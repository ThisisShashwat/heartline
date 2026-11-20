"""How each column of the cohort table is spread, and which subjects stand out in it (backlog T079,
docs/cohort.md).

For a column the median, the 10th and 90th percentile (linear interpolation between the closest
ranks, as the table's own percentiles are) and the median absolute deviation (MAD) are taken over
the subjects that have a value. A subject is an outlier when its robust z, the distance from the
median over 1.4826 times the MAD, is beyond a limit (3.5 unless asked otherwise). 1.4826 makes the
MAD an estimate of a standard deviation for data shaped like a bell, and the limit is a
convention, not a finding.

Two cases say so and report no outlier: fewer than 8 subjects with a value, because a median and a
MAD of a handful of numbers say nothing about what is usual, and a MAD of 0, because more than half
of the subjects share one value and the distance from it cannot be scaled. Neither divides by
zero, and neither falls back to a standard deviation, which one outlier would inflate until it hid
itself. Every output carries `NOT_A_VERDICT`.
"""

import math
import statistics
from dataclasses import dataclass

from heartline.cohort.columns import cohort_columns
from heartline.cohort.table import CohortTable
from heartline.features.groups import all_features
from heartline.features.registry import Feature
from heartline.flags.rules import all_flags

NOT_A_VERDICT = "An outlier is unusual compared with this cohort and says nothing about why."
MIN_SUBJECTS = 8
DEFAULT_LIMIT = 3.5
NORMAL_SCALE = 1.4826


@dataclass(frozen=True)
class Outlier:
    subject: str
    value: float
    z: float  # the robust z, negative below the median


@dataclass(frozen=True)
class Spread:
    column: str
    subjects: int  # how many subjects have a value
    median: float | None  # None when no subject has a value
    p10: float | None
    p90: float | None
    mad: float | None
    outliers: tuple[Outlier, ...]  # the most distant first, then by subject name
    note: str | None  # why no outlier is reported, None when the test was made


@dataclass(frozen=True)
class Outliers:
    limit: float
    columns: tuple[Spread, ...]
    note: str = NOT_A_VERDICT


def find_outliers(
    table: CohortTable, limit: float = DEFAULT_LIMIT, columns: list[str] | None = None
) -> Outliers:
    """The spread of each numeric column of `table` (those in `columns`, in that order, when
    given) and its outliers beyond `limit`.

    Raises ValueError for a limit that is not a positive number and a column that is not a numeric
    column of the table.
    """
    _check_limit(limit)
    numeric = [column.name for column in table.columns if column.numeric]
    names = numeric if columns is None else _checked(columns, numeric)
    subjects = table.values("subject")
    return Outliers(limit, tuple(_spread(table, name, subjects, limit) for name in names))


def refuse_a_cohort_of_fewer_than_two(stored: list[str]) -> None:
    """Raises ValueError, saying why, for no subject at all and for one: an outlier is unusual
    compared with the rest of a cohort, and a cohort of one has no rest."""
    if not stored:
        raise ValueError("no subject has heartbeats in this database, so there is no cohort")
    if len(stored) == 1:
        raise ValueError(
            "an outlier is unusual compared with the rest of a cohort, and this database has one "
            f"subject, {stored[0]!r}, so it has no rest. Import more subjects."
        )


def check_request(
    limit: float, columns: list[str] | None, features: list[Feature] | None = None
) -> None:
    """The refusals of `find_outliers` for a table of `features` (every registered one when None)
    and every flag, before it is built (building it takes about a second a subject, so a typo
    should not cost minutes)."""
    _check_limit(limit)
    if columns is not None:
        chosen = all_features() if features is None else features
        numeric = [c.name for c in cohort_columns(chosen, all_flags()) if c.numeric]
        _checked(columns, numeric)


def _check_limit(limit: float) -> None:
    if not (0 < limit < math.inf):
        raise ValueError(f"the outlier limit must be a positive number, got {limit!r}")


def _checked(columns: list[str], numeric: list[str]) -> list[str]:
    unknown = [name for name in columns if name not in numeric]
    if unknown:
        raise ValueError(f"not numeric columns of the cohort table: {', '.join(unknown)}")
    return columns


def _spread(table: CohortTable, column: str, subjects: list[str], limit: float) -> Spread:
    found = [
        (subject, float(value))
        for subject, value in zip(subjects, table.values(column), strict=True)
        if value is not None
    ]
    values = [value for _, value in found]
    if not values:
        return Spread(column, 0, None, None, None, None, (), _too_few(0))
    median = statistics.median(values)
    mad = statistics.median(abs(value - median) for value in values)
    spread = (len(values), median, quantile(values, 0.1), quantile(values, 0.9), mad)
    if len(values) < MIN_SUBJECTS:
        return Spread(column, *spread, (), _too_few(len(values)))
    if mad == 0:
        return Spread(column, *spread, (), "the median absolute deviation is 0")
    return Spread(column, *spread, _beyond(found, median, mad, limit), None)


def _too_few(count: int) -> str:
    return f"{count} subjects have a value, and fewer than {MIN_SUBJECTS} say nothing about usual"


def _beyond(
    found: list[tuple[str, float]], median: float, mad: float, limit: float
) -> tuple[Outlier, ...]:
    scored = [(subject, value, (value - median) / (NORMAL_SCALE * mad)) for subject, value in found]
    far = [Outlier(*item) for item in scored if abs(item[2]) > limit]
    return tuple(sorted(far, key=lambda o: (-abs(o.z), o.subject)))


def quantile(values: list[float], share: float) -> float:
    """The linear interpolation between the closest ranks of the sorted `values` (not empty)."""
    ranked = sorted(values)
    position = share * (len(ranked) - 1)
    low = int(position)
    high = min(low + 1, len(ranked) - 1)
    return ranked[low] + (ranked[high] - ranked[low]) * (position - low)


def as_dict(result: Outliers) -> dict:
    """The outliers as plain data for JSON: the sentence, the limit and, for each column, its
    spread and its outliers."""
    return {
        "note": result.note,
        "limit": result.limit,
        "min_subjects": MIN_SUBJECTS,
        "columns": [
            {
                "column": spread.column,
                "subjects": spread.subjects,
                "median": spread.median,
                "p10": spread.p10,
                "p90": spread.p90,
                "mad": spread.mad,
                "note": spread.note,
                "outliers": [
                    {"subject": o.subject, "value": o.value, "z": o.z} for o in spread.outliers
                ],
            }
            for spread in result.columns
        ],
    }
