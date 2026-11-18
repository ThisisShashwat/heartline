"""Hackatime's `durations_by_day` (R3): hand-computed goldens, then the link back to R1.

R3 is non-AI seconds in total plus AI seconds for each 24 hour slice counted from the start of the
range. The reference comparison is in test_reference.py.
"""

import math
import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.reference import HEARTBEATABLE
from durations.spec import BARE
from factories import EPOCH, TICK, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.by_day import DAY_SECONDS, MAX_DAYS, ByDay, durations_by_day
from heartline.durations.hackatime import Hackatime

DAY = DAY_SECONDS
AI = "ai coding"


def test_the_day_limit_is_the_one_in_heartbeatable_rb():
    found = re.search(r"DURATION_MAX_DAYS = (\d+)", HEARTBEATABLE.read_text("utf-8"))
    assert found, "heartbeatable.rb no longer defines DURATION_MAX_DAYS like this"
    assert int(found[1]) == MAX_DAYS


def beats(*points):
    """Heartbeats from (offset from EPOCH in seconds, category) pairs, each with its own entity."""
    return [
        heartbeat(time=EPOCH + offset, entity=f"/f{n}.py", category=category)
        for n, (offset, category) in enumerate(points)
    ]


def by_day(con, days, timeout_s=120.0):
    return durations_by_day(con, "heartbeats", EPOCH, EPOCH + days * DAY, timeout_s)


def test_the_slices_the_ai_split_and_the_cap(load, shared):
    # A range of three days from EPOCH. Each gap belongs to the heartbeat that ends it:
    #   30 coding after 0: gap 30, other.
    #   100 ai after 30: gap 70, AI day 0.
    #   86,410 ai after 100: gap 86,310, capped to 120, AI day 1.
    #   86,460 coding after 86,410: gap 50, other.
    #   172,805 ai after 86,460: gap 86,345, capped to 120, AI day 2.
    #   172,905 ai after 172,805: gap 100, AI day 2.
    # Other is 30 + 50 = 80. AI is 70, 120 and 120 + 100 = 220. All together 490.
    points = [
        (0, "coding"),
        (30, "coding"),
        (100, AI),
        (86_410, AI),
        (86_460, "coding"),
        (172_805, AI),
        (172_905, AI),
    ]
    load(beats(*points))
    assert by_day(shared, 3) == ByDay(80.0, (70.0, 120.0, 220.0))


def test_a_heartbeat_at_a_slice_boundary_is_in_the_slice_that_starts_there(load, shared):
    # AI heartbeats at 0, 86,399, 86,400, 172,799 and 172,800 over three days. Slices start at 0,
    # 86,400 and 172,800, and a gap belongs to the slice of the heartbeat that ends it.
    #   86,399: gap 86,399, capped to 120, slice 0.
    #   86,400: gap 1, slice 1.   172,799: gap 86,399, capped to 120, slice 1.
    #   172,800: gap 1, slice 2.
    # Slice 0 gets 120, slice 1 gets 1 + 120 = 121, slice 2 gets 1.
    load(beats((0, AI), (86_399, AI), (86_400, AI), (172_799, AI), (172_800, AI)))
    assert by_day(shared, 3) == ByDay(0.0, (120.0, 121.0, 1.0))


def test_it_adds_up_to_the_ungrouped_total_of_the_range(load, shared):
    # The same heartbeats under R1 over the same window: 30 + 70 + 120 + 50 + 120 + 100 = 490.
    points = [(0, "coding"), (30, "coding"), (100, AI), (86_410, AI), (86_460, "coding")]
    load(beats(*points, (172_805, AI), (172_905, AI)))
    result = by_day(shared, 3)
    total = result.other_s + sum(result.ai_s)
    window = (EPOCH, EPOCH + 3 * DAY + 1)
    credits = Hackatime().credits(shared, "heartbeats", EngineParams(window=window))
    assert total == credits.aggregate("sum(credit_s)").fetchall()[0][0] == 490.0


def test_a_range_of_seven_days_is_allowed_and_one_second_more_is_not(shared):
    # Checked before anything is read, so an empty database is enough.
    assert len(durations_by_day(shared, "heartbeats", EPOCH, EPOCH + 7 * DAY).ai_s) == 7
    with pytest.raises(ValueError, match="range spans more than 7 days"):
        durations_by_day(shared, "heartbeats", EPOCH, EPOCH + 7 * DAY + 1)


def test_a_range_that_ends_before_it_starts_is_an_error(shared):
    with pytest.raises(ValueError, match="ends before it starts"):
        durations_by_day(shared, "heartbeats", EPOCH + 1, EPOCH)


def test_the_number_of_ai_slices_is_the_number_of_days_rounded_up(load, shared):
    load(beats((0, AI), (10, AI)))
    assert len(by_day(shared, 1).ai_s) == 1
    half_days = durations_by_day(shared, "heartbeats", EPOCH, EPOCH + 2.5 * DAY)
    assert half_days.ai_s == (10.0, 0.0, 0.0)


def test_no_heartbeats_give_zeros(load, shared):
    # The query returns no row here, and a port for one subject returns zeros.
    load([])
    assert by_day(shared, 2) == ByDay(0.0, (0.0, 0.0))


def test_a_heartbeat_with_no_category_is_in_neither_column(load, shared):
    # No category at 0 and 60, coding at 30. The gap ending at 30 is 30 and other. The gap ending
    # at 60 is 30 and belongs to a heartbeat whose `ai` is NULL: it is in no column. R1 would
    # count 60 and R3 counts 30.
    load(beats((0, None), (30, "coding"), (60, None)))
    assert by_day(shared, 1) == ByDay(30.0, (0.0,))


def test_an_ai_gap_ending_exactly_at_the_end_of_a_whole_day_range_is_lost(load, shared):
    # One day from EPOCH. AI at 10 and at 86,400 (the end is in range): the gap is 86,390, capped
    # to 120, in slice 86,400 / 86,400 = 1, and there is only slice 0. Both columns miss it.
    load(beats((10, AI), (DAY, AI)))
    assert by_day(shared, 1) == ByDay(0.0, (0.0,))


def test_the_window_includes_both_ends_and_narrows_before_gaps_are_measured(load, shared):
    # Heartbeats at -50, 0, 40 and 100 for the window [0, 40]: the one before the start is out, so
    # 0 is first and earns nothing, 40 earns 40, 100 is past the end. Both ends are in.
    load(beats((-50, "coding"), (0, "coding"), (40, "coding"), (100, "coding")))
    result = durations_by_day(shared, "heartbeats", EPOCH, EPOCH + 40)
    assert result == ByDay(40.0, (0.0,))


def test_the_timeout_can_be_changed(load, shared):
    # A gap of 1,000 at a 900 s timeout is capped at 900.
    load(beats((0, "coding"), (1_000, "coding")))
    assert by_day(shared, 1, timeout_s=900.0) == ByDay(900.0, (0.0,))


def spans():
    """Window lengths in seconds, multiples of 1/1024, that are not a whole number of days (a
    heartbeat at the very end of a whole-day range falls in a slice with no column)."""
    return (
        st.integers(1, 7 * DAY * TICK - 1)
        .filter(lambda ticks: ticks % (DAY * TICK) != 0)
        .map(lambda ticks: ticks / TICK)
    )


@given(
    rows=heartbeat_lists(projects=("ai", "human")),
    back=st.integers(0, 2 * DAY * TICK),
    span=spans(),
)
def test_other_plus_ai_equals_the_ungrouped_total_of_the_same_window(
    load_bare, shared, rows, back, span
):
    # The docstring of `durations_by_day`: a user's seconds add up to `duration_seconds` over the
    # same range. It holds here because every heartbeat has a category and the range is not a
    # whole number of days.
    rows = [
        row.model_copy(update={"category": AI if row.project == "ai" else "coding"}) for row in rows
    ]
    load_bare(rows)
    first = min((row.time for row in rows), default=EPOCH)
    start = first - back / TICK
    end = start + span
    result = durations_by_day(shared, BARE, start, end)
    window = (start, math.nextafter(end, math.inf))
    credits = Hackatime().credits(shared, BARE, EngineParams(window=window))
    expected = credits.aggregate("coalesce(sum(credit_s), 0)").fetchall()[0][0]
    assert result.other_s + sum(result.ai_s) == expected
