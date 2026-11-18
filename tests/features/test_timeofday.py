"""The time-of-day features, each case worked out by hand from the UTC instants.

The features are read in a zone, so one set of instants is checked in several. Zones used: UTC,
Asia/Kolkata (UTC+5:30, no daylight saving) and America/New_York (UTC-5 in winter, UTC-4 from 12
March to 5 November 2023). 14 November 2023 is a Tuesday, 12 March and 5 November 2023 are Sundays.
The night is from 22:00 up to, not including, 06:00 local time.

A. Four heartbeats at Kolkata 23:50, 23:58, 00:05 and 00:10 (18:20, 18:28, 18:35 and 18:40 UTC on
   Tuesday 14 November, gaps of 480, 420 and 300 s, one session), which is across local midnight:
     Kolkata    start 23 + 50/60, Tuesday (2), all four at night, hours {23, 0} so 2/24
     UTC        start 18 + 20/60, Tuesday (2), none at night, hours {18} so 1/24
     New York   13:20 to 13:40 (EST): start 13 + 20/60, Tuesday (2), none at night, 1/24
B. 19:00 and 19:10 UTC on Tuesday: Kolkata 00:30 and 00:40 on Wednesday (3), start 0.5, both at
   night, hours {0}, 1/24. In UTC: Tuesday (2), start 19, not night, 1/24.
C. UTC 05:58, 05:59, 06:00, 06:01 and, hours later, 21:58, 21:59, 22:00, 22:01: the night starts at
   22:00 and ends before 06:00, so 05:58 and 05:59 are night and 06:00 is not (2 of 4), and 22:00
   and 22:01 are night and 21:59 is not (2 of 4). Starts 5 + 58/60 and 21 + 58/60, hours
   {5, 6} and {21, 22}: 2/24 each.
D. New York on Sunday 12 March 2023, when the clocks go from 02:00 EST (07:00 UTC) to 03:00 EDT:
     06:50, 07:05, 07:20 UTC are 01:50 EST, 03:05 EDT, 03:20 EDT (gaps of 900 s, one session):
       start 1 + 50/60, Sunday (7), all night, hours {1, 3} (there is no 02:00 hour) so 2/24
     09:50, 10:00, 10:10 UTC are 05:50, 06:00, 06:10 EDT: start 5 + 50/60, Sunday (7), only 05:50 is
       night so 1/3, hours {5, 6} so 2/24 (at a fixed UTC-5 they would be 04:50, 05:00 and 05:10,
       all night, and start 4 + 50/60)
E. New York on Sunday 5 November 2023, when the clocks go from 02:00 EDT (06:00 UTC) back to 01:00
   EST: 05:50, 06:05, 06:20 UTC are 01:50 EDT, 01:05 EST, 01:20 EST (gaps of 900 s). The session
   starts at 01:50, the first heartbeat in time, and not at the smallest wall clock 01:05: start
   1 + 50/60, Sunday (7), all night, the hour 1 happens twice and counts once: 1/24.
F. Every 600 s from 00:00 UTC on Tuesday 14 November to 00:00 on the 15th, 145 heartbeats in one
   session: start 0, Tuesday (2), hours all 24 so 1. Night: 00:00 to 05:50 is 6 hours of 6 = 36,
   22:00 to 23:50 is 2 hours of 6 = 12, and the last heartbeat at 00:00 makes 49 of 145.
G. One heartbeat at 09:30:30.5 UTC: start 9 + 30/60 + 30.5/3600.
"""

from datetime import UTC, datetime

import pytest

from factories import KOLKATA, KOLKATA_MIDNIGHT, heartbeat
from features.evaluation import assert_same, evaluate
from heartline.durations.base import EngineParams
from heartline.features.groups import timeofday

NEW_YORK = "America/New_York"


def utc(year, month, day, hour, minute, second=0.0):
    return datetime(year, month, day, hour, minute, int(second), tzinfo=UTC).timestamp() + (
        second % 1
    )


def put(store, times):
    store([heartbeat(time=time, entity=f"/f{n}.py") for n, time in enumerate(times)])


def features(con, zone):
    return evaluate(con, timeofday.FEATURES, params=EngineParams(tz=zone))


def expect(start, weekday, night, hours):
    return {
        "start_hour_local": start,
        "start_weekday_local": weekday,
        "night_share": night,
        "active_hours_fraction": hours / 24,
    }


@pytest.fixture
def across_kolkata_midnight(store):
    put(store, [KOLKATA_MIDNIGHT + offset for offset in (-600, -120, 300, 600)])


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        (KOLKATA, expect(23 + 50 / 60, 2, 1.0, 2)),
        ("UTC", expect(18 + 20 / 60, 2, 0.0, 1)),
        (NEW_YORK, expect(13 + 20 / 60, 2, 0.0, 1)),
    ],
)
def test_a_session_across_local_midnight_in_three_zones(
    con, across_kolkata_midnight, zone, expected
):
    (row,) = features(con, zone)
    assert_same(row, expected)


def test_the_weekday_is_the_local_one(con, store):
    put(store, [utc(2023, 11, 14, 19, 0), utc(2023, 11, 14, 19, 10)])
    assert_same(features(con, KOLKATA)[0], expect(0.5, 3, 1.0, 1))
    assert_same(features(con, "UTC")[0], expect(19.0, 2, 0.0, 1))


def test_the_night_starts_at_22_and_ends_before_6(con, store):
    put(
        store,
        [utc(2023, 11, 14, 5, m) for m in (58, 59)]
        + [utc(2023, 11, 14, 6, m) for m in (0, 1)]
        + [utc(2023, 11, 14, 21, m) for m in (58, 59)]
        + [utc(2023, 11, 14, 22, m) for m in (0, 1)],
    )
    morning, evening = features(con, "UTC")
    assert_same(morning, expect(5 + 58 / 60, 2, 0.5, 2))
    assert_same(evening, expect(21 + 58 / 60, 2, 0.5, 2))


def test_the_clocks_going_forward_in_a_zone_with_daylight_saving(con, store):
    clocks = [(6, 50), (7, 5), (7, 20), (9, 50), (10, 0), (10, 10)]  # UTC
    put(store, [utc(2023, 3, 12, hour, minute) for hour, minute in clocks])
    before_and_after, after = features(con, NEW_YORK)
    assert_same(before_and_after, expect(1 + 50 / 60, 7, 1.0, 2))
    assert_same(after, expect(5 + 50 / 60, 7, 1 / 3, 2))
    # The same instants in a zone with no daylight saving give another day's hours.
    assert_same(features(con, KOLKATA)[1], expect(15 + 20 / 60, 7, 0.0, 1))


def test_the_clocks_going_back_start_the_session_at_its_first_heartbeat(con, store):
    put(store, [utc(2023, 11, 5, 5, 50), utc(2023, 11, 5, 6, 5), utc(2023, 11, 5, 6, 20)])
    (row,) = features(con, NEW_YORK)
    assert_same(row, expect(1 + 50 / 60, 7, 1.0, 1))


def test_a_session_that_runs_round_the_clock_covers_every_hour(con, store):
    midnight = utc(2023, 11, 14, 0, 0)
    put(store, [midnight + 600 * n for n in range(145)])
    (row,) = features(con, "UTC")
    assert_same(row, expect(0.0, 2, 49 / 145, 24))


def test_the_start_hour_has_the_seconds_as_a_fraction(con, store):
    put(store, [utc(2023, 11, 14, 9, 30, 30.5)])
    (row,) = features(con, "UTC")
    assert_same(row, expect(9 + 30 / 60 + 30.5 / 3600, 2, 0.0, 1))


def test_a_zone_that_does_not_exist_is_refused(con, store):
    put(store, [utc(2023, 11, 14, 9, 30)])
    with pytest.raises(ValueError, match="unknown time zone 'Mars/Olympus'"):
        features(con, "Mars/Olympus")


def test_every_time_of_day_feature_is_checked_by_the_cases():
    assert {f.name for f in timeofday.FEATURES} == set(expect(0, 0, 0, 0))
