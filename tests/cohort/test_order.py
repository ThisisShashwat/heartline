"""The table does not depend on the order the subjects were imported in (T078), and a bad argument
is refused before any subject is read.

`seq` numbers heartbeats in the order they were stored, so two orders give different numbers to
the same heartbeats; nothing in a row may follow them.
"""

import duckdb
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from factories import dyadic_times, heartbeat
from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch
from heartline.store.migrate import migrate

SUBJECTS = ("ann", "ben", "cy")
FEATURES = ("distinct_entities", "entity_switches_per_min", "write_ratio", "credited_s_hackatime")

rows = st.lists(
    st.builds(
        heartbeat,
        time=dyadic_times(3 * 86_400),
        entity=st.sampled_from(["/a.py", "/b.py", "/c.js"]),
        project=st.sampled_from(["p", "q", None]),
        category=st.sampled_from(["coding", "ai coding", "browsing"]),
        is_write=st.sampled_from([True, False, None]),
    ),
    max_size=25,
)


def database(by_subject: dict[str, list], order: list[str]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    migrate(con)
    for subject in order:
        insert_batch(
            con, create_import(con, subject, "hackatime-export"), subject, by_subject[subject]
        )
    return con


def differences(a, b):
    """(subject, column, value in a, value in b) for every value that differs. A float is the same
    to a billionth: a session's values are added in the order the join gives them, which follows
    `seq`, so a sum can differ in its last digit (T076a)."""
    names = [column.name for column in a.columns]
    return [
        (row_a[0], name, x, y)
        for row_a, row_b in zip(a.rows, b.rows, strict=True)
        for name, x, y in zip(names, row_a, row_b, strict=True)
        if not same(x, y)
    ]


def same(x, y):
    if isinstance(x, float) and isinstance(y, float):
        return x == pytest.approx(y, rel=1e-9, abs=1e-9)
    return x == y


# Each example builds two databases and two tables of three subjects, about a second a subject
# whatever its size, so the examples are few (an order that matters shows on the first) and the
# features are one of each kind: a count, a window over neighbours, a ratio and a credit.
@settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    data=st.fixed_dictionaries(dict.fromkeys(SUBJECTS, rows)),
    order=st.permutations(SUBJECTS),
)
def test_the_table_is_the_same_whatever_order_the_subjects_were_imported_in(data, order):
    first, second = database(data, list(SUBJECTS)), database(data, order)
    chosen = [f for f in all_features() if f.name in FEATURES]
    assert len(chosen) == len(FEATURES)
    try:
        a = build_cohort_table(first, EngineParams(), chosen)
        b = build_cohort_table(second, EngineParams(), chosen)
    finally:
        first.close()
        second.close()
    assert a.columns == b.columns
    assert a.values("subject") == sorted(s for s in SUBJECTS if data[s])
    assert differences(a, b) == []


def test_a_time_zone_that_does_not_exist_is_refused(con):
    with pytest.raises(ValueError, match="unknown time zone 'Mars/Base'"):
        build_cohort_table(con, EngineParams(tz="Mars/Base"))


@pytest.mark.parametrize("threshold_s", [0.0, -1.0, float("inf")])
def test_a_threshold_that_is_not_positive_is_refused(con, threshold_s):
    with pytest.raises(ValueError, match="session threshold must be a positive number"):
        build_cohort_table(con, EngineParams(), threshold_s=threshold_s)


def test_a_repeated_feature_is_refused_naming_its_columns(con):
    one = all_features()[0]
    with pytest.raises(ValueError, match=rf"names must be unique, repeated: {one.name}_p50"):
        build_cohort_table(con, EngineParams(), [one, one])


def test_a_label_for_a_subject_nobody_stored_is_refused(con):
    insert_batch(con, create_import(con, "ann", "hackatime-export"), "ann", [heartbeat()])
    with pytest.raises(ValueError, match="labels for subjects with no heartbeats: 'zed'"):
        build_cohort_table(con, EngineParams(), labels={"ann": "x", "zed": "y"})


def test_no_subject_is_a_table_with_no_rows(con):
    table = build_cohort_table(con, EngineParams())
    assert table.rows == ()
    assert table.columns
