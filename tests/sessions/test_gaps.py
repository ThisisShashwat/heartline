"""The gap report: a histogram, the longest gaps, and what each engine cuts.

Goldens are worked out by hand. The synthetic day has gaps of 30, 30, 30, 300, 30, 1,200, 600, 600,
10,800 and 30 s, 13,650 s in all, and the engines credit 750, 1,650 and 450 s of them (the table in
docs/durations.md), so they cut 12,900, 12,000 and 13,200 s.
"""

from itertools import pairwise
from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from factories import EPOCH, TICK, TIMEOUTS, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.ingest.runner import import_file
from heartline.sessions.gaps import EDGES, build_gap_report

EXAMPLES = Path(__file__).parents[2] / "docs" / "examples"
NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023, the first heartbeat of the synthetic day
ONE_TICK = 1 / TICK
ALL = EngineParams()


def put(load, offsets, **fields):
    load([heartbeat(time=EPOCH + at, entity=f"/f{n}.py", **fields) for n, at in enumerate(offsets)])


def report(shared, engines=None, params=ALL, top=10):
    return build_gap_report(shared, "me", engines, params, top)


def counts(result):
    """Gaps per bin, bin 0 first, the empty ones as 0."""
    return [bin_.gaps for bin_ in result.bins]


@pytest.fixture
def synthetic_day(con):
    import_file(con, EXAMPLES / "synthetic-day.json", "demo")
    return con


def test_the_synthetic_day_histogram(synthetic_day):
    result = build_gap_report(synthetic_day, "demo", None, ALL)
    # 30 s gaps: five, in (15, 30]. 300 in (120, 300], 600 twice in (300, 600], 1,200 in
    # (900, 1,800] and 10,800 in (3,600, 10,800].
    assert result.gaps == 10
    assert counts(result) == [0, 0, 0, 0, 5, 0, 0, 1, 2, 0, 1, 0, 1, 0]
    assert [bin_.seconds for bin_ in result.bins if bin_.gaps] == [
        150.0,
        300.0,
        1200.0,
        1200.0,
        10_800.0,
    ]
    assert [bin_.share for bin_ in result.bins if bin_.gaps] == [0.5, 0.1, 0.2, 0.1, 0.1]


def test_the_synthetic_day_engines(synthetic_day):
    # Hackatime (120 s): gaps of 300, 1,200, 600, 600 and 10,800 are above it, each cut to 120:
    # (300 - 120) + (1,200 - 120) + 2 x (600 - 120) + (10,800 - 120) = 12,900.
    # WakaTime (900 s): 1,200 and 10,800 are dropped, 12,000 s.
    # Wakapi (600 s, strict): the two gaps of exactly 600 are dropped too, 600 + 600 + 1,200 +
    # 10,800 = 13,200 s, and four gaps are at least 600.
    result = build_gap_report(synthetic_day, "demo", None, ALL)
    found = {
        e.name: (e.timeout_s, e.gaps, e.at_or_above, e.short_of_full, e.lost_s)
        for e in result.engines
    }
    assert found == {
        "hackatime": (120.0, 10, 5, 5, 12_900.0),
        "wakatime": (900.0, 10, 2, 2, 12_000.0),
        "wakapi": (600.0, 10, 4, 4, 13_200.0),
    }
    assert [e.at_or_above_share for e in result.engines] == [0.5, 0.2, 0.4]


def test_the_longest_gaps_with_the_project_either_side(synthetic_day):
    result = build_gap_report(synthetic_day, "demo", None, ALL, top=3)
    assert [(g.start - NINE, g.end - NINE, g.gap_s) for g in result.longest] == [
        (2820.0, 13_620.0, 10_800.0),  # 09:47:00 to 12:47:00
        (420.0, 1620.0, 1200.0),  # 09:07:00 to 09:27:00
        (2220.0, 2820.0, 600.0),  # 09:37:00 to 09:47:00, the later of the two gaps of 600 s
    ]
    assert (result.longest[0].project_before, result.longest[0].project_after) == ("demo", "demo")


def test_a_gap_on_a_bin_edge_is_in_the_bin_that_ends_there(shared, load):
    # Gaps of 0 (a tie), 1, 1 + 1/1024, 120, 120 + 1/1024, 10,800 and 10,800 + 1/1024 s.
    # Bins are upper-inclusive: 0 in the first bin, 1 in (0, 1], 1 + 1/1024 in (1, 5], 120 in
    # (60, 120], 120 + 1/1024 in (120, 300], 10,800 in (3,600, 10,800] and the last above it.
    gaps = [0, 1, 1 + ONE_TICK, 120, 120 + ONE_TICK, 10_800, 10_800 + ONE_TICK]
    times = [0]
    for gap in gaps:
        times.append(times[-1] + gap)
    put(load, times)
    assert counts(report(shared)) == [1, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 1, 1]


def test_the_bins_are_the_edges_and_one_more(shared, load):
    put(load, [0, 10])
    result = report(shared)
    assert len(result.bins) == len(EDGES) + 1
    assert (result.bins[0].low, result.bins[0].high) == (None, 0)
    assert (result.bins[7].low, result.bins[7].high) == (120, 300)
    assert (result.bins[-1].low, result.bins[-1].high) == (10_800, None)


def test_a_gap_of_exactly_the_cap_is_at_or_above_it_and_is_credited_in_full(shared, load):
    # Gaps of 120 and 120 + 1/1024 s. Hackatime credits the first in full (it earns 120 either
    # way) and cuts the second by a tick: two gaps at or above 120, one short of full, 1/1024 lost.
    put(load, [0, 120, 240 + ONE_TICK])
    (hackatime,) = report(shared, ["hackatime"]).engines
    assert (hackatime.at_or_above, hackatime.short_of_full, hackatime.lost_s) == (2, 1, ONE_TICK)


def test_wakapi_drops_a_gap_of_exactly_its_timeout(shared, load):
    # One gap of 600 s: WakaTime (900 s) credits it, Wakapi's comparison is strict, so it drops
    # it: at or above, short of full and 600 s lost.
    put(load, [0, 600])
    found = {e.name: (e.at_or_above, e.short_of_full, e.lost_s) for e in report(shared).engines}
    assert found == {
        "hackatime": (1, 1, 480.0),
        "wakatime": (0, 0, 0.0),
        "wakapi": (1, 1, 600.0),
    }


def test_no_gaps_when_there_is_one_heartbeat(shared, load):
    put(load, [0])
    result = report(shared)
    assert result.gaps == 0
    assert counts(result) == [0] * (len(EDGES) + 1)
    assert [bin_.share for bin_ in result.bins] == [0.0] * (len(EDGES) + 1)
    assert result.longest == []
    assert [(e.gaps, e.at_or_above_share, e.lost_s) for e in result.engines] == [(0, None, 0.0)] * 3


def test_the_scope_and_the_window_narrow_the_chain_first(shared, load):
    # Coding at 0 and 200 with browsing at 100: all three give gaps of 100 and 100. Under
    # `coding_only` the chain is the two coding heartbeats and the gap is 200. A window from 100
    # leaves the heartbeats at 100 and 200 and one gap of 100.
    load(
        [
            heartbeat(time=EPOCH, entity="/a.py"),
            heartbeat(time=EPOCH + 100, entity="/b.py", category="browsing"),
            heartbeat(time=EPOCH + 200, entity="/c.py"),
        ]
    )
    assert [g.gap_s for g in report(shared).longest] == [100.0, 100.0]
    coding = report(shared, params=EngineParams(scope="coding_only"))
    assert [g.gap_s for g in coding.longest] == [200.0]
    windowed = report(shared, params=EngineParams(window=(EPOCH + 100, EPOCH + 300)))
    assert [g.gap_s for g in windowed.longest] == [100.0]


def test_the_top_limits_the_longest_and_a_tie_lists_the_later_gap_first(shared, load):
    # Gaps of 50, 50 and 10 s: the later of the two 50 s gaps comes first.
    put(load, [0, 50, 100, 110])
    result = report(shared, top=2)
    assert [(g.start - EPOCH, g.gap_s) for g in result.longest] == [(50.0, 50.0), (0.0, 50.0)]


def test_the_project_either_side_of_a_gap(shared, load):
    load(
        [
            heartbeat(time=EPOCH, entity="/a.py", project="api"),
            heartbeat(time=EPOCH + 10, entity="/b.py", project=None),
            heartbeat(time=EPOCH + 70, entity="/c.py", project="web"),
        ]
    )
    result = report(shared)
    assert [(g.gap_s, g.project_before, g.project_after) for g in result.longest] == [
        (60.0, None, "web"),
        (10.0, "api", None),
    ]


def test_an_unknown_engine_is_refused(shared, load):
    put(load, [0])
    with pytest.raises(ValueError, match="unknown engine 'nope'"):
        report(shared, ["nope"])


# --- properties -----------------------------------------------------------------------------


def chain_gaps(rows):
    times = sorted(row.time for row in rows)
    return [later - earlier for earlier, later in pairwise(times)]


@settings(max_examples=30, deadline=None)
@given(rows=heartbeat_lists(), timeout=TIMEOUTS)
def test_the_report_agrees_with_the_gaps_of_the_sorted_times(shared, load, rows, timeout):
    assume(rows)
    load(rows)
    gaps = chain_gaps(rows)
    result = report(shared, ["hackatime", "wakatime"], EngineParams(timeout_s=timeout))
    # Every gap is in exactly one bin and the bins hold all of the time between first and last.
    assert result.gaps == sum(counts(result)) == len(gaps)
    assert sum(bin_.seconds for bin_ in result.bins) == sum(gaps)
    # Hackatime cuts each gap to the timeout, WakaTime drops the gaps above it.
    hackatime, wakatime = result.engines
    assert hackatime.lost_s == sum(max(gap - timeout, 0.0) for gap in gaps)
    assert wakatime.lost_s == sum(gap for gap in gaps if gap > timeout)
    for engine in (hackatime, wakatime):
        assert engine.gaps == len(gaps)
        assert engine.at_or_above == sum(1 for gap in gaps if gap >= timeout)
        assert engine.short_of_full == sum(1 for gap in gaps if gap > timeout)
    assert [g.gap_s for g in result.longest] == sorted(gaps, reverse=True)[:10]


@settings(max_examples=30, deadline=None)
@given(rows=heartbeat_lists(), top=st.integers(1, 5))
def test_the_longest_gaps_are_the_longest_gaps(shared, load, rows, top):
    assume(rows)
    load(rows)
    result = report(shared, ["hackatime"], top=top)
    assert [g.gap_s for g in result.longest] == sorted(chain_gaps(rows), reverse=True)[:top]
    assert all(g.end - g.start == g.gap_s for g in result.longest)
