"""`round_the_clock_days`: local days on which heartbeats that no editor filled in fall in at least
22 of the 24 clock hours (backlog T107).

The days are in `--tz` (UTC unless a case says otherwise). A heartbeat with a `lineno`, a
`cursorpos` or a `human_line_changes` is an editor's and is left out of the count, so a day of
someone's own typing never counts, whatever hours it covers. Midnight UTC of 15 November 2023 is
`DAY`.

    15 Nov: one heartbeat in each of the clock hours 0 to 21 (22 hours)             fires
    16 Nov: hours 0 to 20 (21 hours)                                                misses
    17 Nov: hours 0 to 23 (24 hours)                                                fires
    18 Nov: hours 0 to 23, every heartbeat with a `lineno`                          misses
    19 Nov: 22 hours of agent heartbeats and 2 more hours of editor ones            fires with 22
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from factories import heartbeat
from flags.evaluation import run
from heartline.durations.base import EngineParams

DAY = 1_700_006_400  # 00:00:00 UTC on 15 November 2023
DAY_S = 86_400


def at_hours(day, hours, **fields):
    """A heartbeat at the start of each clock hour of `hours` on day number `day` (0 is DAY)."""
    return [(DAY + day * DAY_S + h * 3600, fields) for h in hours]


def put(store, *groups):
    store(
        [
            heartbeat(time=float(at), entity=f"/g{g}/f{n}", **fields)
            for g, group in enumerate(groups)
            for n, (at, fields) in enumerate(group)
        ]
    )


def days(result):
    return [(round((row.start_time - DAY) / DAY_S), row.value) for row in result.evidence]


def week():
    return (
        at_hours(0, range(22)),
        at_hours(1, range(21)),
        at_hours(2, range(24)),
        at_hours(3, range(24), lineno=4),
        at_hours(4, range(22)) + at_hours(4, [22, 23], cursorpos=7),
    )


def test_22_hours_fire_and_21_or_an_editors_day_do_not(con, store):
    put(store, *week())
    result = run(con, "round_the_clock_days")
    assert result.count == 3
    assert days(result) == [(0, 22.0), (2, 24.0), (4, 22.0)]
    assert result.evidence[0].detail == (
        "heartbeats in 22 of the 24 clock hours of 2023-11-15, 22 of them"
    )
    assert result.evidence[2].detail.startswith(
        "heartbeats in 22 of the 24 clock hours of 2023-11-19"
    )


def test_the_hours_are_a_setting(con, store):
    put(store, *week())
    at_21 = run(con, "round_the_clock_days", {"min_hours": 21.0})
    assert [d for d, _ in days(at_21)] == [0, 1, 2, 4]
    assert [d for d, _ in days(run(con, "round_the_clock_days", {"min_hours": 24.0}))] == [2]


def test_the_same_rows_make_other_days_in_another_zone(con, store):
    # In Asia/Kolkata (+5:30) the 22 hours of the first day fall in two local days of 19 and 4.
    put(store, at_hours(0, range(22)))
    assert run(con, "round_the_clock_days").count == 1
    assert run(con, "round_the_clock_days", params=EngineParams(tz="Asia/Kolkata")).count == 0


def local_day(year, month, day, zone, steps):
    """A heartbeat every half hour from local midnight, `steps` of them."""
    start = datetime(year, month, day, tzinfo=ZoneInfo(zone)).timestamp()
    return [(start + 1800 * n, {}) for n in range(steps)]


def test_a_day_with_a_25_hour_clock_has_24_clock_hours(con, store):
    # New York went back an hour on 5 November 2023: 25 hours, and the wall clock shows 24.
    put(store, local_day(2023, 11, 5, "America/New_York", 50))
    zone = EngineParams(tz="America/New_York")
    result = run(con, "round_the_clock_days", {"min_hours": 24.0}, zone)
    assert result.count == 1
    assert result.evidence[0].value == 24.0


def test_a_day_with_a_23_hour_clock_has_23_clock_hours(con, store):
    # ... and forward on 12 March 2023: 23 hours.
    put(store, local_day(2023, 3, 12, "America/New_York", 46))
    zone = EngineParams(tz="America/New_York")
    assert run(con, "round_the_clock_days", {}, zone).evidence[0].value == 23.0
    assert run(con, "round_the_clock_days", {"min_hours": 24.0}, zone).count == 0


def test_an_unknown_zone_is_an_error(con, store):
    put(store, *week())
    with pytest.raises(ValueError, match="unknown time zone"):
        run(con, "round_the_clock_days", params=EngineParams(tz="Nowhere/Land"))
