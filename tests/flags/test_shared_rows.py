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
from heartline.flags.rules import all_flags, get_flag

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


STORED = ["seq", "time", "entity", "user_agent", "ai_model", "created_at", "is_write", "branch"]


def test_the_shared_table_keeps_the_stored_columns_a_flag_names_and_seq_and_time():
    flags = [get_flag("future_time"), get_flag("write_ratio_extreme")]
    named = evaluate.stored_columns_named(flags, STORED)
    # future_time reads created_at, write_ratio_extreme reads is_write; nothing else is named.
    assert named == ["seq", "time", "created_at", "is_write"]


def test_a_column_that_is_named_by_one_flag_only_is_kept_for_all(con):
    flags = [get_flag("future_time"), get_flag("single_entity_loop")]
    assert "entity" in evaluate.stored_columns_named(flags, STORED)
    assert "entity" not in evaluate.stored_columns_named(flags[:1], STORED)


def test_the_shared_query_names_the_kept_columns_and_not_the_rest(con, store, monkeypatch):
    # The table that made 10 million heartbeats peak at 5 GB had every stored column, and the flags
    # name 10 of 36 (T076). The SQL given to `temp_table` has the kept ones and not the others.
    put_two_sessions(store)
    queries = []
    real = evaluate.temp_table

    def spy(con, name, query):
        queries.append(query)
        return real(con, name, query)

    monkeypatch.setattr(evaluate, "temp_table", spy)
    together(con)
    (query,) = queries
    assert 'h."entity"' in query
    assert 'h."user_agent"' not in query
    assert 'h."dedupe_key"' not in query
    assert "h.*" not in query
