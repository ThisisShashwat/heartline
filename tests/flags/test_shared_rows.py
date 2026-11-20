"""Flags that run together read one table of the rows, made once (T076).

Each flag that is about sessions used to sessionize the whole subject again, 11 to 20 s each at
10 million heartbeats. Running them together now sessionizes once into a temporary table, and the
results must be the ones each flag gives alone.

Two sessions of `/loop.py`, 2,000 s apart (more than the 900 s threshold):

- session 0: 60 heartbeats 10 s apart, `ai coding`, one entity, every third a write
- session 1: 40 heartbeats 130 s apart, `coding`, one entity, every other a write
"""

import pytest

from factories import heartbeat
from flags.evaluation import T
from heartline.durations.base import EngineParams
from heartline.flags import evaluate
from heartline.flags.evaluate import build_flag_report
from heartline.flags.rules import all_flags

SECOND_SESSION = T + 590 + 2000


def put_two_sessions(store):
    first = [
        heartbeat(time=T + 10 * n, entity="/loop.py", category="ai coding", is_write=n % 3 == 0)
        for n in range(60)
    ]
    second = [
        heartbeat(
            time=SECOND_SESSION + 130 * n, entity="/loop.py", category="coding", is_write=n % 2 == 0
        )
        for n in range(40)
    ]
    store(first + second)


def together(con, ids=None):
    return build_flag_report(con, "me", ids, EngineParams(), limit=50).results


def alone(con, flag_id):
    (result,) = together(con, [flag_id])
    return result


def temp_tables(con):
    return con.execute("SELECT table_name FROM duckdb_tables() WHERE temporary").fetchall()


def test_every_flag_gives_the_same_result_together_as_alone(con, store):
    put_two_sessions(store)
    results = together(con)
    assert [r.flag.id for r in results] == [flag.id for flag in all_flags()]
    assert results == [alone(con, flag.id) for flag in all_flags()]


def test_the_comparison_is_not_empty(con, store):
    # The two sessions give evidence to the flags about timing, one entity and AI time, so the
    # equality above compares real rows.
    put_two_sessions(store)
    found = {r.flag.id: r.count for r in together(con) if r.count}
    assert {"metronomic_cadence", "gaps_just_above_cap", "single_entity_loop"} <= set(found)
    assert found["metronomic_cadence"] == 2  # both sessions have gaps of one length
    assert found["gaps_just_above_cap"] == 1  # only session 1, with 130 s against a cap of 120


def test_a_threshold_reaches_the_shared_rows(con, store):
    # At 100 s every 130 s gap splits session 1 into heartbeats of their own, so a flag about the
    # sessions' gaps has nothing left to say about it.
    put_two_sessions(store)
    report = build_flag_report(con, "me", None, EngineParams(), 50, threshold_s=100.0)
    counts = {r.flag.id: r.count for r in report.results}
    assert counts["gaps_just_above_cap"] == 0
    assert counts["metronomic_cadence"] == 1  # session 0 only


def test_no_table_is_left_behind(con, store):
    put_two_sessions(store)
    together(con)
    assert temp_tables(con) == []


@pytest.fixture
def made(monkeypatch):
    """The names of the temporary tables `build_flag_report` makes, in order."""
    names = []
    real = evaluate.temp_table

    def spy(con, name, query):
        names.append(name)
        return real(con, name, query)

    monkeypatch.setattr(evaluate, "temp_table", spy)
    return names


@pytest.mark.parametrize(
    ("ids", "tables"),
    [
        (["metronomic_cadence"], 0),  # a lone flag has nothing to share
        (["future_time", "late_arrival"], 0),  # none of them is about sessions
        (["metronomic_cadence", "future_time"], 1),
        (["metronomic_cadence", "gaps_just_above_cap", "single_entity_loop"], 1),
        (None, 1),  # all ten, seven of them about sessions, make the table once
    ],
)
def test_the_rows_are_made_once_and_only_when_flags_share_them(con, store, made, ids, tables):
    put_two_sessions(store)
    together(con, ids)
    assert made == [evaluate.SHARED_ROWS] * tables
