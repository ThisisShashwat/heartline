"""Labelling sessions with runs, on three runs worked out by hand.

Offsets are seconds after 09:00:00 UTC on 14 November 2023 (the default threshold of 900 s):

    runs:       A [900, 1000)   B [1000, 2000)   C [5000, open)   D [10000, 11000)
    heartbeats: -5000 (before every run)   900, 960, 990 (in A)   1000, 1030 (in B)
                3000 (between B and C)     5000, 5100, 5200 (in C, which has no end)
                D has none

Over the whole subject the heartbeats 900 to 1030 are one session, because the gap from 990 to
1000 is 10 s. Inside the runs they are two: A has 3 heartbeats over 90 s (gaps of 60 and 30, so
Hackatime credits 90) and B has 2 over 30 s (credit 30). C has 3 heartbeats over 200 s (gaps of 100
and 100, credit 200). Nothing is made of -5000 and 3000, which are in no window, and D gives no
rows. Each run's sessions count from 0.
"""

import pytest

from factories import heartbeat
from features.evaluation import NINE
from heartline.durations.base import EngineParams
from heartline.durations.report import subject_relation
from heartline.features.assemble import META_COLUMNS, feature_table
from heartline.features.groups import all_features, timing
from heartline.features.labels import LABEL_COLUMNS, RunWindow, labelled_table

INF = float("inf")
RUNS = [
    RunWindow("A", "autonomous", "v1", NINE + 900, NINE + 1000),
    RunWindow("B", "autonomous", "v2", NINE + 1000, NINE + 2000),
    RunWindow("C", None, None, NINE + 5000, INF),
    RunWindow("D", "autonomous", "v1", NINE + 10_000, NINE + 11_000),
]
OFFSETS = [-5000, 900, 960, 990, 1000, 1030, 3000, 5000, 5100, 5200]


@pytest.fixture
def stored(con, store):
    store([heartbeat(time=NINE + at, entity=f"/f{n}.py") for n, at in enumerate(OFFSETS)])
    return con


def table(con, windows, params=None, features=None):
    with subject_relation(con, "me") as relation:
        found = labelled_table(
            con, relation, "me", params or EngineParams(), features or all_features(), windows
        )
        return [dict(zip(found.columns, row, strict=True)) for row in found.fetchall()]


def test_each_run_is_its_own_session_even_when_runs_follow_each_other(stored):
    rows = table(stored, RUNS)
    assert [(r["run_id"], r["session_id"], r["heartbeats"]) for r in rows] == [
        ("A", 0, 3),
        ("B", 0, 2),
        ("C", 0, 3),
    ]
    with subject_relation(stored, "me") as relation:
        whole = feature_table(stored, relation, "me", EngineParams(), all_features())
        merged = [row[whole.columns.index("heartbeats")] for row in whole.fetchall()]
    assert merged == [1, 5, 1, 3]  # -5000; 900 to 1030 as one session; 3000; and C


def test_the_label_columns_sit_between_the_identity_columns_and_the_features(stored):
    with subject_relation(stored, "me") as relation:
        found = labelled_table(stored, relation, "me", EngineParams(), all_features(), RUNS)
        assert found.columns == [
            *META_COLUMNS,
            *LABEL_COLUMNS,
            *(f.name for f in all_features()),
        ]
    assert LABEL_COLUMNS == ("run_id", "label", "wakatime_cli")


def test_the_label_and_the_version_come_from_the_run(stored):
    rows = table(stored, RUNS)
    assert [(r["label"], r["wakatime_cli"]) for r in rows] == [
        ("autonomous", "v1"),
        ("autonomous", "v2"),
        (None, None),
    ]


def test_the_features_are_those_of_the_heartbeats_inside_the_window(stored):
    a, b, c = table(stored, RUNS)
    assert (a["start_time"], a["end_time"], a["wall_s"]) == (NINE + 900, NINE + 990, 90.0)
    assert (b["start_time"], b["end_time"], b["wall_s"]) == (NINE + 1000, NINE + 1030, 30.0)
    assert (a["credited_s_hackatime"], b["credited_s_hackatime"]) == (90.0, 30.0)
    assert (c["wall_s"], c["credited_s_hackatime"]) == (200.0, 200.0)


def test_heartbeats_in_no_window_are_left_out_and_an_empty_run_gives_no_rows(stored):
    rows = table(stored, RUNS)
    assert sum(r["heartbeats"] for r in rows) == 8  # not the ones at -5000 and 3000
    assert "D" not in {r["run_id"] for r in rows}


def test_the_rows_are_in_time_order(stored):
    starts = [r["start_time"] for r in table(stored, RUNS[::-1])]
    assert starts == sorted(starts)


def test_a_since_until_window_narrows_every_run(stored):
    # Of [950, 1020): A keeps [950, 1000) with the heartbeats at 960 and 990, B keeps [1000, 1020)
    # with the one at 1000, and C ([5000, open)) is outside it.
    window = EngineParams(window=(NINE + 950, NINE + 1020))
    rows = table(stored, RUNS, params=window)
    assert [(r["run_id"], r["heartbeats"]) for r in rows] == [("A", 2), ("B", 1)]


def test_a_window_with_no_runs_in_it_is_refused(stored):
    with pytest.raises(ValueError, match="leaves no run to label"):
        table(stored, RUNS, params=EngineParams(window=(NINE + 3000, NINE + 4000)))


def test_no_runs_at_all_is_refused_with_how_to_load_them(stored):
    with pytest.raises(ValueError, match="heartline runs load"):
        table(stored, [])


def test_a_feature_list_narrows_the_columns(stored):
    with subject_relation(stored, "me") as relation:
        found = labelled_table(
            stored, relation, "me", EngineParams(), timing.FEATURES[:1], RUNS[:1]
        )
        assert found.columns == [*META_COLUMNS, *LABEL_COLUMNS, "heartbeats"]
