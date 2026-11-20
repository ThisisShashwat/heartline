"""The order of a cohort table's subjects (T081): by name, by one flag or by one column.

Five subjects, worked out by hand (no feature columns: the index has none):

| subject | label  | heartbeats | late_arrival sessions, credit | future_time sessions, credit |
|---------|--------|-----------:|------------------------------:|-----------------------------:|
| ann     | b      | 30         | 2, 100 s                      | 0, 0 s                       |
| bob     | (none) | 10         | 2, 300 s                      | 1, 50 s                      |
| cy      | a      | 20         | 0, 0 s                        | 3, 10 s                      |
| dee     | b      | 30         | 5, 20 s                       | 0, 0 s                       |
| eli     | (none) | (none)     | 0, 0 s                        | 0, 0 s                       |

(`eli` has a NULL heartbeats count, as a column of the table can have a NULL for a subject.)
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from budget import examples
from heartline.cohort.columns import (
    cohort_columns,
    flag_credited_name,
    flag_sessions_name,
)
from heartline.cohort.order import check_sort, ordered
from heartline.cohort.table import CohortTable
from heartline.durations.base import EngineParams
from heartline.flags.rules import all_flags

FLAGS = all_flags()
COLUMNS = cohort_columns([], FLAGS)
NAMES = [c.name for c in COLUMNS]
LATE, FUTURE = "late_arrival", "future_time"


def row(subject, label, heartbeats, late=(0, 0.0), future=(0, 0.0)):
    values = dict.fromkeys(NAMES, 0)
    values |= {"subject": subject, "label": label, "heartbeats": heartbeats}
    for flag, (sessions, credited) in ((LATE, late), (FUTURE, future)):
        values[flag_sessions_name(flag)] = sessions
        values[flag_credited_name(flag)] = credited
    return tuple(values[name] for name in NAMES)


ROWS = (
    row("ann", "b", 30, late=(2, 100.0)),
    row("bob", None, 10, late=(2, 300.0), future=(1, 50.0)),
    row("cy", "a", 20, future=(3, 10.0)),
    row("dee", "b", 30, late=(5, 20.0)),
    row("eli", None, None),
)


def table(rows=ROWS) -> CohortTable:
    return CohortTable(tuple(COLUMNS), tuple(rows), EngineParams(), 900.0, "x")


def order(sort):
    return [r[0] for r in ordered(table(), sort, FLAGS).rows]


def test_by_default_the_subjects_are_in_name_order():
    shuffled = table([ROWS[3], ROWS[0], ROWS[4], ROWS[2], ROWS[1]])
    assert [r[0] for r in ordered(shuffled, None, FLAGS).rows] == ["ann", "bob", "cy", "dee", "eli"]
    assert [r[0] for r in ordered(shuffled, "subject", FLAGS).rows] == [
        "ann",
        "bob",
        "cy",
        "dee",
        "eli",
    ]


def test_a_flag_puts_the_most_sessions_of_its_evidence_first_then_the_most_credit():
    # late_arrival: dee 5, then bob and ann with 2 each (bob has more credit), then cy and eli with
    # none (a tie, so the name decides)
    assert order(LATE) == ["dee", "bob", "ann", "cy", "eli"]
    assert order(FUTURE) == ["cy", "bob", "ann", "dee", "eli"]


def test_a_column_of_numbers_puts_the_largest_first_and_a_subject_without_one_last():
    assert order("heartbeats") == ["ann", "dee", "cy", "bob", "eli"]  # 30 and 30 by name, NULL last
    assert order(flag_credited_name(LATE)) == ["bob", "ann", "dee", "cy", "eli"]


def test_the_label_puts_a_subject_without_one_last():
    assert order("label") == ["cy", "ann", "dee", "bob", "eli"]


def test_the_rows_themselves_are_not_changed_only_their_order():
    assert sorted(ordered(table(), LATE, FLAGS).rows) == sorted(ROWS)
    assert ordered(table(), LATE, FLAGS).columns == table().columns


@given(st.permutations(ROWS), st.sampled_from([None, "label", LATE, FUTURE, "heartbeats"]))
@examples(60)
def test_the_order_does_not_depend_on_the_order_the_rows_came_in(rows, sort):
    assert ordered(table(rows), sort, FLAGS).rows == ordered(table(), sort, FLAGS).rows


@pytest.mark.parametrize("sort", [None, "subject", "label", LATE, "heartbeats", "sessions"])
def test_what_can_be_given_is_accepted(sort):
    check_sort(sort, FLAGS, COLUMNS)


@pytest.mark.parametrize(
    "sort",
    ["nope", f"{LATE},{FUTURE}", f"{LATE} {FUTURE}", "rank", "total", "flag_late_arrival", ""],
)
def test_anything_else_is_refused_and_says_what_can_be_given(sort):
    with pytest.raises(ValueError, match=r"cannot sort by .*give one flag id \(.*\) or one column"):
        check_sort(sort, FLAGS, COLUMNS)


def test_no_key_combines_two_flags():
    ids = {flag.id for flag in FLAGS}
    for column in NAMES:
        assert len([i for i in ids if i in column]) <= 1, column
