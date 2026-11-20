"""Outliers by robust z, and the two cases that say so and report none (T079).

**Worked by hand, a cohort of nine** with one column, `x`: 1, 2, 3, 4, 5, 6, 7, 8 and 100.

- median: the fifth of the nine, 5.
- 10th percentile: position 0.1 * 8 = 0.8, so 1 + 0.8 * (2 - 1) = 1.8. 90th percentile: position
  7.2, so 8 + 0.2 * (100 - 8) = 26.4.
- distances from 5: 4, 3, 2, 1, 0, 1, 2, 3 and 95, in order 0, 1, 1, 2, 2, 3, 3, 4, 95, whose
  fifth is 2: the MAD is 2.
- the scale is 1.4826 * 2 = 2.9652. The robust z of 100 is 95 / 2.9652 = 32.04 and that of 1 is
  -4 / 2.9652 = -1.349. Only 100 is beyond 3.5, so it is the one outlier.

**The edge of the limit**, a column of nine: -2, -1, -1, 0, 0, 0, 1, 1 and 2.9652. Its median is 0
and its distances are 0, 0, 0, 1, 1, 1, 1, 2 and 2.9652, whose fifth is 1: a MAD of 1, so the
scale is 1.4826 and the last value has z = 2.9652 / 1.4826 = 2 exactly. At a limit of 2 it is not
beyond it, and at 1.99 it is.
"""

import json
import math

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from heartline.cohort.columns import Column
from heartline.cohort.outliers import (
    DEFAULT_LIMIT,
    MIN_SUBJECTS,
    NORMAL_SCALE,
    NOT_A_VERDICT,
    as_dict,
    check_request,
    find_outliers,
    refuse_a_cohort_of_fewer_than_two,
)
from heartline.cohort.table import CohortTable
from heartline.durations.base import EngineParams
from heartline.features.groups import all_features

SUBJECT = Column("subject", "VARCHAR", "The subject.")
X = Column("x", "DOUBLE", "A number.")


def cohort_of(values, names=None, column=X):
    """A cohort table of one number per subject, the subjects named s1, s2 ... unless `names`."""
    names = names or [f"s{n}" for n in range(1, len(values) + 1)]
    rows = tuple((name, value) for name, value in zip(names, values, strict=True))
    return CohortTable((SUBJECT, column), rows, EngineParams(), 900.0, "0" * 12)


def only(result):
    (spread,) = result.columns
    return spread


NINE = [1, 2, 3, 4, 5, 6, 7, 8, 100]
EDGE = [-2, -1, -1, 0, 0, 0, 1, 1, 2.9652]


def test_the_figures_worked_out_by_hand_for_nine_subjects():
    spread = only(find_outliers(cohort_of(NINE)))
    assert (spread.subjects, spread.median, spread.mad) == (9, 5.0, 2.0)
    assert spread.p10 == pytest.approx(1.8)
    assert spread.p90 == pytest.approx(26.4)
    assert spread.note is None
    (outlier,) = spread.outliers
    assert (outlier.subject, outlier.value) == ("s9", 100.0)
    assert outlier.z == pytest.approx(95 / 2.9652)


def test_a_value_below_the_median_has_a_negative_z():
    spread = only(find_outliers(cohort_of([-100, 1, 2, 3, 4, 5, 6, 7, 8]), limit=3.5))
    (outlier,) = spread.outliers
    assert outlier.subject == "s1"
    assert outlier.z < -3.5


def test_a_z_exactly_at_the_limit_is_not_beyond_it():
    assert 2.9652 / (NORMAL_SCALE * 1.0) == 2.0
    assert only(find_outliers(cohort_of(EDGE), limit=2.0)).outliers == ()
    (outlier,) = only(find_outliers(cohort_of(EDGE), limit=1.99)).outliers
    assert outlier.subject == "s9"
    assert outlier.z == 2.0


def test_the_default_limit_is_three_and_a_half():
    assert DEFAULT_LIMIT == 3.5
    assert find_outliers(cohort_of(NINE)).limit == 3.5


def test_the_scale_is_what_makes_the_mad_a_standard_deviation():
    assert NORMAL_SCALE == 1.4826


@pytest.mark.parametrize("count", [0, 1, 7])
def test_fewer_than_eight_subjects_says_so_and_reports_no_outlier(count):
    values = [1, 2, 3, 4, 5, 6, 1000][:count]
    spread = only(find_outliers(cohort_of(values)))
    assert spread.outliers == ()
    assert spread.note == f"{count} subjects have a value, and fewer than 8 say nothing about usual"
    assert spread.subjects == count


def test_the_spread_is_still_reported_for_fewer_than_eight():
    spread = only(find_outliers(cohort_of([1, 2, 3, 4, 5, 6, 1000])))
    assert (spread.median, spread.mad) == (4.0, 2.0)
    assert spread.p10 == pytest.approx(1.6)


def test_eight_subjects_is_enough():
    assert MIN_SUBJECTS == 8
    spread = only(find_outliers(cohort_of([1, 2, 3, 4, 5, 6, 7, 1000])))
    assert spread.note is None
    assert [o.subject for o in spread.outliers] == ["s8"]


def test_a_subject_with_no_value_is_not_counted():
    spread = only(find_outliers(cohort_of([1, 2, 3, 4, 5, 6, 7, None, 1000])))
    assert spread.subjects == 8
    assert [o.subject for o in spread.outliers] == ["s9"]
    short = only(find_outliers(cohort_of([1, 2, 3, 4, 5, 6, None, None, 1000])))
    assert short.subjects == 7
    assert short.outliers == ()
    assert short.note is not None


def test_a_mad_of_zero_says_so_and_does_not_divide():
    spread = only(find_outliers(cohort_of([5, 5, 5, 5, 5, 5, 5, 5, 9])))
    assert spread.mad == 0.0
    assert spread.outliers == ()
    assert spread.note == "the median absolute deviation is 0"
    assert spread.median == 5.0


def test_the_outliers_come_most_distant_first_then_by_name():
    values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, -300, 300, 200]
    names = [f"n{n:02d}" for n in range(len(values))]
    spread = only(find_outliers(cohort_of(values, names)))
    assert [o.subject for o in spread.outliers] == ["n11", "n12", "n13"]
    tied = only(find_outliers(cohort_of([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 300, 300], None)))
    assert [o.subject for o in tied.outliers] == ["s12", "s13"]


def test_every_output_carries_the_sentence():
    result = find_outliers(cohort_of(NINE))
    assert result.note == NOT_A_VERDICT
    assert "unusual compared with this cohort" in NOT_A_VERDICT
    assert "says nothing about why" in NOT_A_VERDICT
    assert as_dict(result)["note"] == NOT_A_VERDICT
    assert json.loads(json.dumps(as_dict(result)))["note"] == NOT_A_VERDICT
    assert as_dict(find_outliers(cohort_of([])))["note"] == NOT_A_VERDICT


def test_the_dict_is_json_and_says_the_minimum():
    loaded = json.loads(json.dumps(as_dict(find_outliers(cohort_of(NINE)))))
    assert loaded["limit"] == 3.5
    assert loaded["min_subjects"] == 8
    (column,) = loaded["columns"]
    assert column["column"] == "x"
    assert column["outliers"] == [{"subject": "s9", "value": 100.0, "z": 95 / 2.9652}]
    assert (column["median"], column["mad"], column["note"]) == (5.0, 2.0, None)


def test_only_numeric_columns_are_looked_at_and_a_column_can_be_asked_for(table):
    numeric = {c.name for c in table.columns if c.numeric}
    assert {s.column for s in find_outliers(table).columns} == numeric
    assert "label" not in numeric
    chosen = find_outliers(table, columns=["sessions", "heartbeats"])
    assert [s.column for s in chosen.columns] == ["sessions", "heartbeats"]


def test_a_column_that_is_not_numeric_or_not_there_is_refused(table):
    with pytest.raises(ValueError, match="not numeric columns of the cohort table: label"):
        find_outliers(table, columns=["label"])
    with pytest.raises(ValueError, match="not numeric columns of the cohort table: nope"):
        find_outliers(table, columns=["sessions", "nope"])


@pytest.mark.parametrize("limit", [0.0, -1.0, math.inf, math.nan])
def test_a_limit_that_is_not_a_positive_number_is_refused(limit):
    with pytest.raises(ValueError, match="the outlier limit must be a positive number"):
        find_outliers(cohort_of(NINE), limit=limit)


def test_the_request_is_checked_before_any_table_exists():
    check_request(DEFAULT_LIMIT, None)
    check_request(1.0, ["sessions", "heartbeats"])
    with pytest.raises(ValueError, match="the outlier limit must be a positive number"):
        check_request(0.0, None)
    with pytest.raises(ValueError, match="not numeric columns of the cohort table: label"):
        check_request(DEFAULT_LIMIT, ["sessions", "label"])


def test_a_table_without_features_has_no_feature_column_to_ask_for():
    asked = [f"{all_features()[0].name}_p50"]
    check_request(DEFAULT_LIMIT, asked)
    with pytest.raises(ValueError, match="not numeric columns of the cohort table: "):
        check_request(DEFAULT_LIMIT, asked, features=[])
    check_request(DEFAULT_LIMIT, ["sessions", "credited_s_hackatime"], features=[])


@pytest.mark.parametrize(
    ("stored", "reason"),
    [
        ([], "no subject has heartbeats in this database, so there is no cohort"),
        (["only"], "this database has one subject, 'only', so it has no rest. Import more"),
    ],
)
def test_a_cohort_of_none_or_one_is_refused_with_the_reason(stored, reason):
    with pytest.raises(ValueError, match=reason):
        refuse_a_cohort_of_fewer_than_two(stored)


def test_a_cohort_of_two_is_not_refused():
    refuse_a_cohort_of_fewer_than_two(["a", "b"])


def test_the_columns_checked_early_are_the_numeric_ones_of_a_table_with_every_feature(table):
    """A name `check_request` takes is a column `find_outliers` takes of the real table, and a
    name it refuses is one the table refuses."""
    for column in table.columns:
        asked = [column.name]
        if column.numeric:
            check_request(DEFAULT_LIMIT, asked)
            find_outliers(table, columns=asked)
        else:
            with pytest.raises(ValueError, match="not numeric columns"):
                check_request(DEFAULT_LIMIT, asked)
            with pytest.raises(ValueError, match="not numeric columns"):
                find_outliers(table, columns=asked)


def test_the_twelve_subjects_of_the_fixture_have_a_spread_for_every_column(table):
    result = find_outliers(table)
    assert len(result.columns) > 90
    sessions = next(s for s in result.columns if s.column == "sessions")
    assert sessions.subjects == 12
    assert sessions.median is not None
    assert result.note == NOT_A_VERDICT


numbers = st.integers(-50, 50)


def outlier_subjects(values, limit=DEFAULT_LIMIT):
    return [o.subject for o in only(find_outliers(cohort_of(values), limit)).outliers]


@given(
    values=st.lists(numbers, min_size=8, max_size=16),
    scale=st.integers(-5, 5).filter(bool),
    shift=numbers,
)
def test_an_affine_change_of_a_column_changes_no_outlier(values, scale, shift):
    # Not a value within a hair of the limit, where the last bit of a division could tip it.
    before = outlier_subjects(values)
    assume(outlier_subjects(values, DEFAULT_LIMIT * (1 - 1e-6)) == before)
    assume(outlier_subjects(values, DEFAULT_LIMIT * (1 + 1e-6)) == before)
    moved = [scale * value + shift for value in values]
    assert outlier_subjects(moved) == before


@given(values=st.lists(numbers, min_size=8, max_size=16), data=st.data())
def test_reordering_the_subjects_changes_nothing(values, data):
    names = [f"s{n:02d}" for n in range(len(values))]
    order = data.draw(st.permutations(range(len(values))))
    first = only(find_outliers(cohort_of(values, names)))
    shuffled = only(find_outliers(cohort_of([values[i] for i in order], [names[i] for i in order])))
    assert shuffled == first
