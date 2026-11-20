"""The cohort: every subject of the database side by side. A flag is evidence and an outlier is
unusual compared with the others, never a verdict (docs/cohort.md)."""

import duckdb
from fastapi import APIRouter

from heartline.cohort.columns import cohort_columns
from heartline.cohort.evidence import as_dict as evidence_dict
from heartline.cohort.evidence import build_evidence_table
from heartline.cohort.order import check_sort, ordered
from heartline.cohort.outliers import as_dict as outliers_dict
from heartline.cohort.outliers import (
    check_request,
    find_outliers,
    refuse_a_cohort_of_fewer_than_two,
)
from heartline.cohort.table import CohortTable, build_cohort_table
from heartline.cohort.write import as_dict as table_dict
from heartline.features.registry import Feature
from heartline.flags.registry import NOT_A_VERDICT
from heartline.flags.rules import all_flags
from heartline.store.queries import subjects
from heartline.web.deps import Cursor
from heartline.web.models import Cohort, CohortFlags, CohortOutliers
from heartline.web.params import (
    CohortFlagsParams,
    CohortParams,
    CohortWindow,
    OutliersParams,
)

router = APIRouter(prefix="/api/cohort")

# The features' medians and percentiles are most of what a subject costs and the dashboard shows
# none of them, so the table has none. `heartline cohort table --json` has them.
FEATURES: list[Feature] = []


@router.get("")
def cohort(cur: Cursor, query: CohortParams) -> Cohort:
    """What `heartline cohort table --json` prints without the feature columns, with the thresholds
    and flag settings the flags have by default (the API has no `heartline.toml`). Each subject
    costs about half a second."""
    flags = all_flags()
    check_sort(query.sort, flags, cohort_columns(FEATURES, flags))
    table = ordered(_table(cur, query), query.sort, flags)
    return Cohort.model_validate({**table_dict(table), "note": NOT_A_VERDICT, "sort": query.sort})


@router.get("/outliers")
def cohort_outliers(cur: Cursor, query: OutliersParams) -> CohortOutliers:
    """What `heartline cohort outliers --json` prints, over the table `/api/cohort` has (no
    feature columns). A cohort of none or one subject is a 400, and fewer than 8 subjects with a
    value say nothing about what is usual, so the answer gives each column's spread and no outlier
    (`note` says so)."""
    check_request(query.z_limit, query.column, FEATURES)
    refuse_a_cohort_of_fewer_than_two(subjects(cur))
    found = find_outliers(_table(cur, query), query.z_limit, query.column)
    return CohortOutliers.model_validate(outliers_dict(found))


@router.get("/flags")
def cohort_flags(cur: Cursor, query: CohortFlagsParams) -> CohortFlags:
    """What `heartline cohort flags --json` prints: for every subject and flag the pieces of
    evidence, the sessions that hold some and the Hackatime credit inside them, with each flag's
    caveat. Each subject costs about half a second."""
    found = build_evidence_table(
        cur,
        query.engine_params(),
        query.flag,
        None,
        query.threshold,
        None,
        query.sort,
    )
    return CohortFlags.model_validate(evidence_dict(found))


def _table(cur: duckdb.DuckDBPyConnection, query: CohortWindow) -> CohortTable:
    return build_cohort_table(cur, query.engine_params(), FEATURES, None, query.threshold)
