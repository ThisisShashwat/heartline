"""Sessions are maximal runs of heartbeats whose consecutive gaps are at most a threshold.

Goldens are worked out by hand. The Hypothesis tests hold the query to a spec that is a plain loop
and check the properties of architecture.md section 8 on the query's own output, with times that
are multiples of 1/1024 s so no gap is rounded and the boundary is hit exactly.
"""

import math
from itertools import pairwise
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.spec import BARE
from factories import EPOCH, TICK, TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.wakatime import WakaTime
from heartline.ingest.runner import import_file
from heartline.sessions.sessionize import DEFAULT_THRESHOLD_S, sessionize, sessionized, sessions

ALL = EngineParams()
EXAMPLES = Path(__file__).parents[2] / "docs" / "examples"
ONE_TICK = 1 / TICK
NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023, the first heartbeat of the synthetic day


def beats(*offsets, **overrides):
    """Heartbeats `offsets` seconds after `EPOCH`, each with its own entity."""
    return [
        heartbeat(time=EPOCH + at, entity=f"/f{n}.py", **overrides) for n, at in enumerate(offsets)
    ]


def spans(con, relation, threshold, params=ALL):
    """(session, start offset, end offset, heartbeats) per session, offsets from `EPOCH`."""
    return [
        (n, start - EPOCH, end - EPOCH, count)
        for n, start, end, count in sessions(con, relation, params, threshold).fetchall()
    ]


def test_the_default_threshold_is_fifteen_minutes():
    assert DEFAULT_THRESHOLD_S == 900.0


def test_no_heartbeats_make_no_sessions(shared, load):
    load([])
    assert sessionize(shared, "heartbeats", ALL).fetchall() == []
    assert sessions(shared, "heartbeats", ALL).fetchall() == []


def test_one_heartbeat_is_a_session_of_one(shared, load):
    # The only heartbeat has no gap, so it starts session 0 and ends it.
    (seq,) = load(beats(40))
    assert sessionize(shared, "heartbeats", ALL).fetchall() == [(seq, EPOCH + 40, None, True, 0)]
    assert spans(shared, "heartbeats", 900.0) == [(0, 40, 40, 1)]


def test_the_columns_have_the_types_the_callers_join_and_export(shared, load):
    # The running count is a sum of integers, which DuckDB makes a HUGEINT unless the query casts it
    # back (it is a BIGINT, as a `count` was, so the Parquet export and the joins do not change).
    load(beats(0, 2000))
    members = sessionize(shared, "heartbeats", ALL)
    assert [str(t) for t in members.types] == ["BIGINT", "DOUBLE", "DOUBLE", "BOOLEAN", "BIGINT"]


def test_a_gap_of_exactly_the_threshold_joins_and_a_tick_more_splits(shared, load):
    # Heartbeats at 0, 900 and 1,800 + 1/1024 s. The first gap is 900, which is at most the
    # threshold, so 0 and 900 are one session. The second gap is 900 + 1/1024, above it, so the
    # third heartbeat starts session 1.
    load(beats(0, 900, 1800 + ONE_TICK))
    assert spans(shared, "heartbeats", 900.0) == [
        (0, 0, 900, 2),
        (1, 1800 + ONE_TICK, 1800 + ONE_TICK, 1),
    ]


def test_the_same_heartbeats_at_a_threshold_of_two_minutes(shared, load):
    # With 120 s both gaps (900 and 900 + 1/1024) are above it: three sessions of one.
    load(beats(0, 900, 1800 + ONE_TICK))
    assert spans(shared, "heartbeats", 120.0) == [
        (0, 0, 0, 1),
        (1, 900, 900, 1),
        (2, 1800 + ONE_TICK, 1800 + ONE_TICK, 1),
    ]


def test_equal_times_never_split_a_session(shared, load):
    # Three heartbeats at 0 and two at 2,000. The ties have gaps of 0 whatever order they come in,
    # the gap between the two times is 2,000 > 900. Two sessions, of 3 and 2.
    load(beats(0, 2000, 0, 2000, 0))
    assert spans(shared, "heartbeats", 900.0) == [(0, 0, 0, 3), (1, 2000, 2000, 2)]


def test_sessions_are_numbered_in_time_order_and_not_in_seq_order(shared, load):
    # Stored as seq 1 at 5,000 s, seq 2 at 0 s and seq 3 at 100 s. Session 0 is seq 2 and 3, and
    # the later seq 1 is session 1. The gaps are 100 and 4,900.
    s = load(beats(5000, 0, 100))
    assert sessionize(shared, "heartbeats", ALL, 900.0).fetchall() == [
        (s[1], EPOCH, None, True, 0),
        (s[2], EPOCH + 100, 100.0, False, 0),
        (s[0], EPOCH + 5000, 4900.0, True, 1),
    ]


def test_the_scope_narrows_the_heartbeats_before_gaps_are_measured(shared, load):
    # Coding at 0 and 200 s with browsing at 100 s between them. With every heartbeat the gaps are
    # 100 and 100 and it is one session at 120 s. Under `coding_only` the browsing heartbeat is
    # not there, the gap is 200 > 120 and the coding heartbeats are two sessions.
    load([*beats(0), *beats(100, category="browsing"), *beats(200)])
    assert spans(shared, "heartbeats", 120.0) == [(0, 0, 200, 3)]
    assert spans(shared, "heartbeats", 120.0, EngineParams(scope="coding_only")) == [
        (0, 0, 0, 1),
        (1, 200, 200, 1),
    ]


def test_the_window_narrows_the_heartbeats_before_gaps_are_measured(shared, load):
    # Heartbeats at 0, 100, 5,000 and 5,100 s. Without a window: two sessions of two (gaps 100,
    # 4,900, 100). With [100, 5,100), the heartbeats at 100 and 5,000 are the only ones, the end is
    # not included, and the first of them starts a session although an earlier heartbeat exists.
    load(beats(0, 100, 5000, 5100))
    assert spans(shared, "heartbeats", 900.0) == [(0, 0, 100, 2), (1, 5000, 5100, 2)]
    window = EngineParams(window=(EPOCH + 100, EPOCH + 5100))
    assert spans(shared, "heartbeats", 900.0, window) == [(0, 100, 100, 1), (1, 5000, 5000, 1)]


@pytest.mark.parametrize("threshold", [0, -1.0, math.nan, math.inf])
def test_a_threshold_that_is_not_a_positive_number_is_refused(shared, threshold):
    with pytest.raises(ValueError, match="positive number"):
        sessionize(shared, "heartbeats", ALL, threshold)


def test_an_unknown_scope_is_refused(shared):
    with pytest.raises(ValueError, match="unknown scope"):
        sessions(shared, "heartbeats", EngineParams(scope="nope"))


# The synthetic day of docs/durations.md, 11 heartbeats from 09:00:00 UTC with gaps (s) of
# 30, 30, 30, 300, 30, 1200, 600, 600, 10800 and 30.
@pytest.fixture
def synthetic_day(con):
    import_file(con, EXAMPLES / "synthetic-day.json", "demo")
    return con


def sizes(con, threshold):
    return [count for _, _, _, count in spans(con, "heartbeats", threshold)]


def test_the_synthetic_day_at_120_seconds_is_six_sessions(synthetic_day):
    # Gaps above 120 s: 300, 1,200, 600, 600 and 10,800 split, so the runs are
    # {1,2,3,4}, {5,6}, {7}, {8}, {9}, {10,11}.
    assert sizes(synthetic_day, 120.0) == [4, 2, 1, 1, 1, 2]


def test_the_synthetic_day_at_15_minutes_is_three_sessions(synthetic_day):
    # Gaps above 900 s: 1,200 and 10,800. The runs are {1..6}, {7,8,9} and {10,11}. The 600 s
    # gaps join, and so do they at 600 s, where a gap of exactly the threshold stays in.
    assert sizes(synthetic_day, 900.0) == [6, 3, 2]
    assert sizes(synthetic_day, 600.0) == [6, 3, 2]
    # In seconds after 09:00:00: 0 to 420 (09:00:00 to 09:07:00), 1,620 to 2,820 (09:27:00 to
    # 09:47:00) and 13,620 to 13,650 (12:47:00 to 12:47:30).
    assert [
        (n, start - NINE, end - NINE, count)
        for n, start, end, count in sessions(synthetic_day, "heartbeats", ALL, 900.0).fetchall()
    ] == [
        (0, 0, 420, 6),
        (1, 1620, 2820, 3),
        (2, 13_620, 13_650, 2),
    ]


def credited_inside(con, threshold):
    """Per session, the wall seconds and what Hackatime credits for the gaps inside it."""
    credit = dict(Hackatime().credits(con, "heartbeats", ALL).project("seq, credit_s").fetchall())
    inside = {}
    for seq, _, gap, starts, session in sessionize(con, "heartbeats", ALL, threshold).fetchall():
        wall, total = inside.get(session, (0.0, 0.0))
        if not starts:
            wall, total = wall + gap, total + credit[seq]
        inside[session] = (wall, total)
    return [inside[n] for n in sorted(inside)]


def test_the_threshold_decides_whether_the_cap_shows_inside_a_session(synthetic_day):
    # At 120 s every gap inside a session is at most Hackatime's cap, so its credit equals the wall
    # time and a credited-over-wall ratio is 1 for every session: it says nothing. At 15 minutes the
    # sessions hold gaps of 300, 600 and 600 s that the cap cuts to 120: session 0 has wall 420 and
    # credit 30 + 30 + 30 + 120 + 30 = 240, session 1 has wall 1,200 and credit 120 + 120 = 240,
    # session 2 has wall 30 and credit 30.
    assert credited_inside(synthetic_day, 120.0) == [
        (90.0, 90.0),
        (30.0, 30.0),
        (0.0, 0.0),
        (0.0, 0.0),
        (0.0, 0.0),
        (30.0, 30.0),
    ]
    assert credited_inside(synthetic_day, 900.0) == [(420.0, 240.0), (1200.0, 240.0), (30.0, 30.0)]


# --- properties -----------------------------------------------------------------------------

THRESHOLDS = TIMEOUTS


def spec_sessions(rows, threshold):
    """`rows` are (seq, time). The seqs of each session, sessions in time order, by a plain loop."""
    ordered = sorted(rows, key=lambda row: (row[1], row[0]))
    result = []
    for n, (seq, time) in enumerate(ordered):
        if n == 0 or time - ordered[n - 1][1] > threshold:
            result.append([])
        result[-1].append(seq)
    return result


def run(shared, load_bare, rows, threshold):
    seqs = load_bare(rows)
    members = sessionize(shared, BARE, ALL, threshold).fetchall()
    return seqs, members, sessions(shared, BARE, ALL, threshold).fetchall()


@given(rows=heartbeat_lists(), threshold=THRESHOLDS)
def test_the_query_equals_the_spec(shared, load_bare, rows, threshold):
    seqs, members, spans_ = run(shared, load_bare, rows, threshold)
    expected = spec_sessions(
        [(seq, row.time) for seq, row in zip(seqs, rows, strict=True)], threshold
    )
    got = {}
    for seq, _, _, _, session in members:
        got.setdefault(session, []).append(seq)
    assert [got[n] for n in sorted(got)] == expected
    assert [count for _, _, _, count in spans_] == [len(group) for group in expected]


@given(rows=heartbeat_lists(), threshold=THRESHOLDS)
def test_sessions_partition_are_ordered_and_split_exactly_on_long_gaps(
    shared, load_bare, rows, threshold
):
    seqs, members, spans_ = run(shared, load_bare, rows, threshold)
    # Every heartbeat is in exactly one session and the sessions are numbered 0, 1, 2, ...
    assert sorted(seq for seq, *_ in members) == seqs
    assert [n for n, *_ in spans_] == list(range(len(spans_)))
    assert sum(count for *_, count in spans_) == len(rows)
    # Ordered and disjoint: a session ends strictly before the next starts.
    for (_, _, end, _), (_, start, _, _) in pairwise(spans_):
        assert end < start
    # Inside a session every gap is at most the threshold, between sessions it is above it.
    previous = None
    for _, _, gap, starts, session in members:
        assert starts == (previous is None or session != previous)
        if previous is None:
            assert gap is None
        elif session == previous:
            assert gap <= threshold
        else:
            assert session == previous + 1
            assert gap > threshold
        previous = session


@given(rows=heartbeat_lists(), low=THRESHOLDS, high=THRESHOLDS)
def test_a_larger_threshold_only_merges_sessions(shared, load_bare, rows, low, high):
    low, high = sorted((low, high))
    load_bare(rows)

    def starts(threshold):
        found = sessionize(shared, BARE, ALL, threshold).fetchall()
        return {seq for seq, _, _, starts, _ in found if starts}

    assert starts(high) <= starts(low)


@given(rows=heartbeat_lists(), threshold=THRESHOLDS, shift=st.integers(0, 365 * 86_400 * TICK))
def test_shifting_every_time_changes_no_session(shared, load_bare, rows, threshold, shift):
    load_bare(rows)
    before = sessionize(shared, BARE, ALL, threshold).project("seq, session").fetchall()
    load_bare([row.model_copy(update={"time": row.time + shift / TICK}) for row in rows])
    after = sessionize(shared, BARE, ALL, threshold).project("seq, session").fetchall()
    assert after == before


@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_at_the_wakatime_timeout_a_session_is_the_time_wakatime_credits(
    shared, load_bare, rows, timeout
):
    # WakaTime credits a gap in full when it is within the timeout and not at all when it is
    # longer, so with the threshold equal to the timeout every gap inside a session is credited
    # and every gap between two is not: the credit inside a session is its wall time.
    load_bare(rows)
    table = WakaTime().credits(shared, BARE, EngineParams(timeout_s=timeout))
    credit = {
        seq: (earned, outcome)
        for seq, earned, outcome in table.project("seq, credit_s, outcome").fetchall()
    }
    inside, first, wall = {}, {}, {}
    for seq, time, _, starts, session in sessionize(shared, BARE, ALL, timeout).fetchall():
        start, _ = wall.get(session, (time, time))
        wall[session] = (start, time)
        if starts:
            first[session] = seq
        else:
            inside[session] = inside.get(session, 0.0) + credit[seq][0]
    for session, (start, end) in wall.items():
        assert inside.get(session, 0.0) == end - start
        if session > 0:
            assert credit[first[session]] == (0.0, "dropped")


def temp_tables(con):
    return con.execute("SELECT table_name FROM duckdb_tables() WHERE temporary").fetchall()


@given(rows=heartbeat_lists(), threshold=THRESHOLDS)
def test_the_materialized_rows_are_the_rows_of_sessionize(shared, load_bare, rows, threshold):
    # A caller that reads the sessions more than once reads them from the table; they have to be
    # the rows, the columns and the types it would have got from `sessionize`.
    load_bare(rows)
    direct = sessionize(shared, BARE, ALL, threshold)
    with sessionized(shared, BARE, ALL, threshold) as table:
        held = shared.table(table)
        assert held.types == direct.types
        assert held.columns == direct.columns
        assert held.order("time, seq").fetchall() == direct.fetchall()


def test_the_materialized_table_is_dropped_when_the_block_ends(shared, load):
    load(beats(0, 10, 2000))
    with sessionized(shared, "heartbeats", ALL, 900.0) as table:
        assert (table,) in temp_tables(shared)
    assert temp_tables(shared) == []


def test_the_materialized_table_is_dropped_when_the_block_fails(shared, load):
    load(beats(0, 10, 2000))
    with pytest.raises(ZeroDivisionError), sessionized(shared, "heartbeats", ALL, 900.0):
        1 / 0  # noqa: B018
    assert temp_tables(shared) == []


@pytest.mark.parametrize("threshold", [0.0, -1.0, math.inf, math.nan])
def test_a_threshold_that_is_refused_leaves_no_table(shared, load, threshold):
    load(beats(0, 10))
    with (
        pytest.raises(ValueError, match="threshold"),
        sessionized(shared, "heartbeats", ALL, threshold),
    ):
        pytest.fail("the block must not run")
    assert temp_tables(shared) == []


def test_a_scope_that_does_not_exist_leaves_no_table(shared, load):
    load(beats(0, 10))
    with (
        pytest.raises(ValueError, match="unknown scope"),
        sessionized(shared, "heartbeats", EngineParams(scope="nope"), 900.0),
    ):
        pytest.fail("the block must not run")
    assert temp_tables(shared) == []
