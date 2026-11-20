"""The cohort table is the per-subject builders side by side (T078).

The cohort fixture has twelve subjects of three profiles. Each value is compared with what the
builders give for that subject alone (`oracle.py`), for every column and every subject, and the
columns are checked as a whole: their order, their types and the rule that no column combines two
flags. A subject the window leaves nothing of has a row of zeros and NULLs and not a missing one.
"""

import pytest

from cohort.oracle import assert_row, expected_values
from factories import heartbeat
from heartline.cohort.columns import FLAG_CREDIT_ENGINE, cohort_columns
from heartline.cohort.table import build_cohort_table
from heartline.durations.base import EngineParams
from heartline.durations.registry import ENGINES
from heartline.features.groups import all_features
from heartline.flags.rules import all_flags
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S
from heartline.store.connect import connect
from heartline.store.imports import create_import
from heartline.store.insert import insert_batch

PARAMS = EngineParams()
START = 1_700_000_000.0


@pytest.fixture(scope="module")
def big(cohort):
    """The twelve subjects of the cohort fixture, read only."""
    connection = connect(cohort.path, read_only=True)
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def table(big):
    return build_cohort_table(big, PARAMS)


def as_dicts(table):
    names = [column.name for column in table.columns]
    return [dict(zip(names, row, strict=True)) for row in table.rows]


def put_subject(con, subject, times):
    import_id = create_import(con, subject, "hackatime-export")
    insert_batch(con, import_id, subject, [heartbeat(time=time) for time in times])


def test_there_is_a_row_for_each_subject_in_name_order(cohort, table):
    assert table.values("subject") == sorted(cohort.labels)
    assert len(table.rows) == 12


def test_each_subject_has_the_label_of_its_profile(cohort, table):
    labels = dict(zip(table.values("subject"), table.values("label"), strict=True))
    assert labels == cohort.labels
    assert set(labels.values()) == {"human", "autonomous", "human-prompted"}


def test_every_value_is_what_the_builders_give_for_the_subject_alone(big, table):
    features = all_features()
    for row in as_dicts(table):
        subject = row.pop("subject")
        row.pop("label")
        assert_row(row, expected_values(big, subject, PARAMS, features, DEFAULT_THRESHOLD_S))


def test_the_columns_are_in_the_documented_order(table):
    names = [column.name for column in table.columns]
    head = ["subject", "label", "heartbeats", "first_time", "last_time", "active_days", "sessions"]
    credits = [f"credited_s_{name}" for name in ENGINES]
    assert names[: len(head) + len(credits)] == head + credits
    rest = names[len(head) + len(credits) :]
    wanted = [f"{f.name}_{suffix}" for f in all_features() for suffix in ("p50", "p90")]
    assert rest[: len(wanted)] == wanted
    flags = [f"flag_{f.id}_{part}" for f in all_flags() for part in ("sessions", "credited_s")]
    assert rest[len(wanted) :] == flags


def test_every_column_has_a_type_and_a_definition_and_the_row_has_a_value_for_each(table):
    assert {column.dtype for column in table.columns} <= {"VARCHAR", "BIGINT", "DOUBLE"}
    assert all(column.definition.endswith(".") for column in table.columns)
    assert all(len(row) == len(table.columns) for row in table.rows)


def test_no_column_combines_two_flags(table):
    ids = [flag.id for flag in all_flags()]
    for column in table.columns:
        named = [i for i in ids if i in column.name or i in column.definition]
        assert len(named) <= 1, (column.name, named)
    assert not [c.name for c in table.columns if c.name in ("rank", "score", "total_flags")]


def test_a_flags_credit_column_says_which_engine_the_seconds_are_from(table):
    seconds = [c for c in table.columns if c.name.startswith("flag_") and c.name.endswith("_s")]
    assert len(seconds) == len(all_flags())
    assert all(FLAG_CREDIT_ENGINE in c.definition for c in seconds)


def test_a_flag_never_has_more_sessions_than_the_subject(table):
    sessions = table.values("sessions")
    for flag in all_flags():
        counts = table.values(f"flag_{flag.id}_sessions")
        assert all(0 <= found <= total for found, total in zip(counts, sessions, strict=True))


def test_the_credit_inside_a_flags_sessions_is_at_most_the_engines_total(table):
    totals = table.values(f"credited_s_{FLAG_CREDIT_ENGINE}")
    for flag in all_flags():
        covered = table.values(f"flag_{flag.id}_credited_s")
        assert all(0 <= s <= total + 1e-6 for s, total in zip(covered, totals, strict=True))


def test_the_flags_find_something_in_the_fixture_or_the_comparison_is_empty(table):
    assert any(any(table.values(f"flag_{flag.id}_sessions")) for flag in all_flags())


def test_a_cohort_of_one_subject_is_valid(con):
    put_subject(con, "only", [START + 10 * n for n in range(30)])
    table = build_cohort_table(con, PARAMS)
    assert table.values("subject") == ["only"]
    assert table.values("heartbeats") == [30]
    assert table.values("sessions") == [1]
    (row,) = as_dicts(table)
    assert_row(
        {k: v for k, v in row.items() if k not in ("subject", "label")},
        expected_values(con, "only", PARAMS, all_features(), DEFAULT_THRESHOLD_S),
    )


def test_a_session_counts_once_however_many_pieces_of_evidence_it_has(con):
    # Two sessions 3,000 s apart (more than the 900 s threshold): 30 heartbeats 10 s apart, of
    # which ten were received two days late, and 20 heartbeats 10 s apart, none late. Hackatime
    # credits 29 gaps of 10 s inside the first session and 19 inside the second. `late_arrival`
    # has ten pieces of evidence, all in the first: one session, covering its 290 s. The total
    # also holds the gap between the sessions, which Hackatime caps at 120 s.
    late = [heartbeat(time=START + 10 * n, created_at=START + 10 * n + 172_800) for n in range(10)]
    on_time = [heartbeat(time=START + 10 * n) for n in range(10, 30)]
    second = [heartbeat(time=START + 3_290 + 10 * n) for n in range(20)]
    insert_batch(con, create_import(con, "me", "hackatime-export"), "me", late + on_time + second)
    (row,) = as_dicts(build_cohort_table(con, PARAMS))
    assert row["sessions"] == 2
    assert row["flag_late_arrival_sessions"] == 1
    assert row["flag_late_arrival_credited_s"] == 290.0
    assert row["credited_s_hackatime"] == 290.0 + 120.0 + 190.0
    assert row["flag_future_time_sessions"] == 0
    assert row["flag_future_time_credited_s"] == 0.0


def test_a_subject_the_window_leaves_nothing_of_has_a_row_of_zeros_and_nulls(con):
    put_subject(con, "inside", [START + 10 * n for n in range(30)])
    put_subject(con, "outside", [START + 1e8 + 10 * n for n in range(30)])
    window = EngineParams(window=(START - 1000, START + 1000))
    table = build_cohort_table(con, window)
    rows = {row["subject"]: row for row in as_dicts(table)}
    assert set(rows) == {"inside", "outside"}
    empty = rows["outside"]
    assert [empty[k] for k in ("heartbeats", "sessions", "active_days")] == [0, 0, 0]
    assert [empty[k] for k in ("first_time", "last_time")] == [None, None]
    assert [empty[f"credited_s_{name}"] for name in ENGINES] == [0.0] * len(ENGINES)
    for column in table.columns:
        if column.name.endswith(("_p50", "_p90")):
            assert empty[column.name] is None, column.name
        if column.name.startswith("flag_"):
            assert empty[column.name] == 0, column.name
    assert rows["inside"]["heartbeats"] == 30
    assert_row(
        {k: v for k, v in empty.items() if k not in ("subject", "label")},
        expected_values(con, "outside", window, all_features(), DEFAULT_THRESHOLD_S),
    )


def test_the_columns_are_those_of_the_features_asked_for(big):
    chosen = [f for f in all_features() if f.name in ("gap_p50_s", "write_ratio")]
    table = build_cohort_table(big, PARAMS, chosen)
    names = [column.name for column in table.columns]
    assert [n for n in names if n.endswith(("_p50", "_p90"))] == [
        "gap_p50_s_p50",
        "gap_p50_s_p90",
        "write_ratio_p50",
        "write_ratio_p90",
    ]
    assert names == [c.name for c in cohort_columns(chosen, all_flags())]


def test_no_feature_at_all_leaves_the_other_columns(big):
    table = build_cohort_table(big, PARAMS, [])
    assert not [c for c in table.columns if c.name.endswith(("_p50", "_p90"))]
    assert "sessions" in {c.name for c in table.columns}
    assert len(table.rows) == 12
