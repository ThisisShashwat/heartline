"""Comparing engines on a hand-built case. The counts and seconds are worked out in the comments."""

import pytest

from factories import EPOCH, heartbeat
from heartline.durations.base import EngineParams
from heartline.durations.compare import Pair, compare, explain
from heartline.durations.hackatime import Hackatime
from heartline.durations.registry import ENGINES

# Gaps 30, 30, 30, 300, 30, 1,200, 600, 600, 10,800, 30 after the first heartbeat.
OFFSETS = [0, 30, 60, 90, 390, 420, 1620, 2220, 2820, 13_620, 13_650]


@pytest.fixture
def day(load, shared):
    load([heartbeat(time=EPOCH + offset, entity=f"/f{n}.py") for n, offset in enumerate(OFFSETS)])
    return shared


def test_pairs_of_outcomes_with_counts_and_seconds(day):
    # Hackatime at 120 s against WakaTime at 900 s.
    #   (first, first)     1 heartbeat, 0 and 0.
    #   (joined, joined)   five gaps of 30 s: 150 and 150.
    #   (capped, joined)   gaps 300, 600, 600: Hackatime 3 * 120 = 360, WakaTime 1,500.
    #   (capped, dropped)  gaps 1,200 and 10,800: Hackatime 2 * 120 = 240, WakaTime 0.
    result = compare(day, "heartbeats", "hackatime", "wakatime", EngineParams())
    assert result.pairs == [
        Pair("capped", "joined", 3, 360.0, 1500.0),
        Pair("capped", "dropped", 2, 240.0, 0.0),
        Pair("joined", "joined", 5, 150.0, 150.0),
        Pair("first", "first", 1, 0.0, 0.0),
    ]
    assert [pair.difference_s for pair in result.pairs] == [1140.0, -240.0, 0.0, 0.0]


def test_the_sides_carry_totals_labels_and_timeouts(day):
    # Totals 360 + 240 + 150 = 750 and 1,500 + 150 = 1,650, and their difference is 1,140 - 240.
    result = compare(day, "heartbeats", "hackatime", "wakatime", EngineParams())
    assert (result.a.engine, result.a.fidelity, result.a.timeout_s, result.a.credited_s) == (
        "hackatime",
        "reference-sql",
        120.0,
        750.0,
    )
    assert (result.b.engine, result.b.timeout_s, result.b.credited_s) == ("wakatime", 900.0, 1650.0)
    assert sum(pair.difference_s for pair in result.pairs) == 900.0


def test_one_timeout_for_both_isolates_the_rule(day):
    # Both at 900 s. Only the gaps of 1,200 s and 10,800 s are over it.
    #   (capped, dropped)  those two: Hackatime 2 * 900 = 1,800, WakaTime 0.
    #   (joined, joined)   the other eight, 30 x 5, 300, 600 and 600: 150 + 300 + 1,200 = 1,650
    #                      from both.
    result = compare(day, "heartbeats", "hackatime", "wakatime", EngineParams(timeout_s=900))
    assert result.pairs[0] == Pair("capped", "dropped", 2, 1800.0, 0.0)
    assert result.pairs[1] == Pair("joined", "joined", 8, 1650.0, 1650.0)
    assert (result.a.timeout_s, result.b.timeout_s) == (900.0, 900.0)


def test_an_engine_compared_with_itself_never_differs(day):
    result = compare(day, "heartbeats", "hackatime", "hackatime", EngineParams())
    assert all(pair.outcome_a == pair.outcome_b for pair in result.pairs)
    assert all(pair.difference_s == 0 for pair in result.pairs)


class LeavesOutTheFirst:
    """Hackatime without its `first` rows, like an engine that removes some heartbeats."""

    name = "leaves-out-the-first"
    fidelity = "documented"
    default_timeout_s = 120.0
    description = "A stub."

    def credits(self, con, relation, params):
        return Hackatime().credits(con, relation, params).filter("outcome != 'first'")


def test_a_heartbeat_one_engine_lacks_pairs_with_none(day, monkeypatch):
    monkeypatch.setitem(ENGINES, LeavesOutTheFirst.name, LeavesOutTheFirst())
    result = compare(day, "heartbeats", "hackatime", LeavesOutTheFirst.name, EngineParams())
    # The first heartbeat has a row only on A's side. The other ten pair up with equal outcomes.
    assert Pair("first", None, 1, 0.0, 0.0) in result.pairs
    assert sum(pair.heartbeats for pair in result.pairs) == len(OFFSETS)
    assert explain(result, Pair("first", None, 1, 0.0, 0.0)) == (
        "hackatime started a chain, leaves-out-the-first left the heartbeat out"
    )
    assert result.a.credited_s == result.b.credited_s == 750.0


def test_a_window_reaches_both_engines(day):
    # Offsets 0, 30, 60, 90 only: one first and three gaps of 30 s, the same for both.
    result = compare(
        day, "heartbeats", "hackatime", "wakatime", EngineParams(window=(EPOCH, EPOCH + 100))
    )
    assert result.pairs == [
        Pair("joined", "joined", 3, 90.0, 90.0),
        Pair("first", "first", 1, 0.0, 0.0),
    ]


def test_grouping_is_refused(day):
    with pytest.raises(ValueError, match="ungrouped"):
        compare(day, "heartbeats", "hackatime", "wakatime", EngineParams(group_by=("project",)))


def test_an_unknown_engine_is_refused(day):
    with pytest.raises(ValueError, match="unknown engine 'nope'"):
        compare(day, "heartbeats", "hackatime", "nope", EngineParams())


def test_explanations_say_what_each_engine_did(day):
    result = compare(day, "heartbeats", "hackatime", "wakatime", EngineParams())
    capped = "hackatime credited the timeout instead of the longer gap"
    assert [explain(result, pair) for pair in result.pairs] == [
        f"{capped}, wakatime credited the whole gap",
        f"{capped}, wakatime credited nothing for the long gap",
        "both credited the whole gap",
        "both started a chain",
    ]
