"""The timing flags: for each, a case that fires and the near misses beside it (backlog T042).

A session here is a chain of heartbeats: a start and then the gaps after it, so the arithmetic is in
the gaps. Chains start 100,000 s or more apart, far beyond the 900 s that ends a session, and every
time is a whole second or a tick (1/1024 s) so that a value at a boundary is exact. The gap into a
session's first heartbeat belongs to no session, which the fourth chain of the first test proves:
it fires although 99,000 s precede it.
"""

import math
from itertools import accumulate

import pytest

from factories import heartbeat
from flags.evaluation import TICK, T, run

CAP = 120.0


def chain(start, gaps):
    """Offsets from `T` of a heartbeat at `start` and one after each gap."""
    return list(accumulate(gaps, initial=start))


def put(store, *chains):
    """Store a heartbeat at each offset of each chain, every one with its own entity."""
    store(
        [
            heartbeat(time=T + at, entity=f"/c{c}/f{n}")
            for c, offsets in enumerate(chains)
            for n, at in enumerate(offsets)
        ]
    )


def spans(result):
    """`(start, end, value)` of each evidence row, the times as offsets from `T`."""
    return [(row.start_time - T, row.end_time - T, row.value) for row in result.evidence]


# --- metronomic_cadence: >= 30 gaps in a session and sd / mean <= 0.1 ---


def metronomic_chains():
    return (
        chain(0, [60] * 30),  # 30 gaps of 60 s: sd 0, cv 0                     YES
        chain(100_000, [60] * 29),  # 29 gaps: one short of 30                   no
        # 15 gaps of 30 and 15 of 90: mean 60, sd = sqrt(30 * 30**2 / 29) = 30.51, cv 0.5085   no
        chain(200_000, [30, 90] * 15),
        # 15 gaps of 59 and 15 of 61: mean 60, sd = sqrt(30 * 1 / 29) = 1.017, cv 0.01695      YES
        chain(300_000, [59, 61] * 15),
        chain(400_000, [0] * 30),  # 30 gaps of 0 s: the mean is 0, there is no cadence         no
    )


def test_a_regular_session_fires_and_the_near_misses_do_not(con, store):
    put(store, *metronomic_chains())
    result = run(con, "metronomic_cadence")
    assert result.count == 2
    assert spans(result) == [
        (0, 1800, 0.0),
        (300_000, 301_800, pytest.approx(math.sqrt(30 / 29) / 60)),
    ]
    first, second = result.evidence
    assert first.detail == "30 gaps in one session, mean 60.0 s, standard deviation 0.00 s"
    assert second.detail == "30 gaps in one session, mean 60.0 s, standard deviation 1.02 s"


def test_the_spread_boundary_is_a_setting(con, store):
    put(store, *metronomic_chains())
    cv = math.sqrt(30 / 29) / 60
    assert run(con, "metronomic_cadence", {"max_cv": cv * (1 + 1e-9)}).count == 2
    only_the_constant_one = run(con, "metronomic_cadence", {"max_cv": cv * (1 - 1e-9)})
    assert spans(only_the_constant_one) == [(0, 1800, 0.0)]


def test_a_spread_of_exactly_the_limit_counts(con, store):
    put(store, *metronomic_chains())
    # the first chain's gaps are all 60 s: its cv is exactly 0, which is not above a limit of 0
    assert spans(run(con, "metronomic_cadence", {"max_cv": 0.0})) == [(0, 1800, 0.0)]


def test_the_length_boundary_is_a_setting(con, store):
    put(store, *metronomic_chains())
    shorter = run(con, "metronomic_cadence", {"min_gaps": 29})
    assert [start for start, _, _ in spans(shorter)] == [0, 100_000, 300_000]


# --- gaps_just_above_cap: >= 10 gaps and >= 1/2 of them in (120, 130] s ---


def test_gaps_just_over_the_cap_fire_and_gaps_at_or_beyond_its_edges_do_not(con, store):
    put(
        store,
        chain(0, [125] * 19),  # 19 of 19 in (120, 130]                                   YES
        chain(100_000, [130] * 10),  # 130 is the upper edge, which is in: 10 of 10         YES
        chain(200_000, [130 + TICK] * 19),  # a tick past the edge: none                    no
        chain(300_000, [120] * 19),  # exactly the cap is not above it: none               no
        chain(400_000, [125] * 9),  # 9 of 9, one short of 10 gaps                          no
        chain(500_000, [125] * 10 + [30] * 10),  # 10 of 20 = 0.5, which is enough          YES
        chain(600_000, [125] * 10 + [30] * 11),  # 10 of 21 = 0.476, under a half           no
    )
    result = run(con, "gaps_just_above_cap")
    assert result.count == 3
    assert spans(result) == [
        (0, 2375, 1.0),  # 19 * 125
        (100_000, 101_300, 1.0),  # 10 * 130
        (500_000, 501_550, 0.5),  # 10 * 125 + 10 * 30 = 1,550
    ]
    assert [row.detail for row in result.evidence] == [
        "19 of 19 gaps (100.0 percent) are longer than 120 s by at most 10 s",
        "10 of 10 gaps (100.0 percent) are longer than 120 s by at most 10 s",
        "10 of 20 gaps (50.0 percent) are longer than 120 s by at most 10 s",
    ]


def test_the_cap_and_the_margin_are_settings(con, store):
    put(store, chain(0, [125] * 10))
    assert run(con, "gaps_just_above_cap").count == 1  # (120, 130]
    assert run(con, "gaps_just_above_cap", {"cap_s": 100.0}).count == 0  # (100, 110]
    assert run(con, "gaps_just_above_cap", {"cap_s": 115.0}).count == 1  # (115, 125]
    assert run(con, "gaps_just_above_cap", {"cap_s": 100.0, "margin_s": 25.0}).count == 1


def test_the_default_cap_is_hackatimes():
    from heartline.flags.rules import get_flag

    assert get_flag("gaps_just_above_cap").settings()["cap_s"] == CAP


# --- continuous_coverage: a session of >= 24 h with no gap over the 900 s session threshold ---


def coverage_chains():
    return (
        chain(0, [600] * 144),  # 145 heartbeats over exactly 86,400 s = 24 h               YES
        chain(200_000, [600] * 143 + [600 - TICK]),  # a tick short of 24 h                  no
        # 78 gaps of 600 s (13 h), one of 1,000 s, 72 of 600 s (12 h). The 1,000 s gap is over
        # 900 s, so it ends a session: 13 h and 12 h.                                       no
        chain(400_000, [600] * 78 + [1000] + [600] * 72),
    )


def test_a_day_without_a_break_fires_and_a_tick_short_or_a_break_does_not(con, store):
    put(store, *coverage_chains())
    result = run(con, "continuous_coverage")
    assert result.count == 1
    assert spans(result) == [(0, 86_400, 24.0)]
    assert result.evidence[0].detail == (
        "one session of 24.0 h with 145 heartbeats, the longest gap inside it 600.0 s"
    )


def test_the_session_threshold_decides_what_a_break_is(con, store):
    put(store, *coverage_chains())
    # At 1,000 s the gap of exactly 1,000 s stays inside the session, which is then
    # 46,800 + 1,000 + 43,200 = 91,000 s = 25.28 h.
    merged = run(con, "continuous_coverage", threshold_s=1000.0)
    assert spans(merged) == [(0, 86_400, 24.0), (400_000, 491_000, pytest.approx(91_000 / 3600))]
    assert merged.evidence[1].detail == (
        "one session of 25.3 h with 152 heartbeats, the longest gap inside it 1000.0 s"
    )


def test_the_span_is_a_setting(con, store):
    put(store, *coverage_chains())
    # 86,400 - 1/1024 s is 23.99999973 h: under 24 h and over 23.9 h
    result = run(con, "continuous_coverage", {"min_hours": 23.9})
    assert [start for start, _, _ in spans(result)] == [0, 200_000]


def test_a_session_of_one_heartbeat_has_no_gap_and_is_no_evidence(con, store):
    put(store, [0.0])
    for flag_id in ("metronomic_cadence", "gaps_just_above_cap", "continuous_coverage"):
        assert run(con, flag_id).count == 0
