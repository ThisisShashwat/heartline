"""Local days and the streak (T026), against numbers worked out by hand.

A day counts when its capped gaps, measured inside the day, add up to at least 900 s to the nearest
second. The streak is the days in a row ending today if it counts and yesterday if not.
"""

from datetime import date

import pytest

from factories import heartbeat
from heartline.sessions.days import STREAK_MAX_DAYS, build_streak, streak_length

# Midnight UTC of 13 to 18 November 2023. 1,700,000,000 is 22:13:20Z on the 14th, which is 80,000 s
# after midnight, so the 14th starts at 1,699,920,000.
DAY = 86_400
MIDNIGHT = {d: 1_699_920_000 + (d - 14) * DAY for d in range(13, 20)}
TEN_AM = 10 * 3600


def run(start, count, step=60.0, **overrides):
    """`count` heartbeats `step` seconds apart from `start`. Gaps add up to (count - 1) * step."""
    return [heartbeat(time=start + step * n, **overrides) for n in range(count)]


def run_then(start, count, last_gap):
    """`count` heartbeats a minute apart, then one more `last_gap` seconds after the last."""
    last = start + 60.0 * (count - 1) + last_gap
    return [*run(start, count), heartbeat(time=last)]


def day_run(day, count, **overrides):
    return run(MIDNIGHT[day] + TEN_AM, count, **overrides)


def streak_of(con, as_of, tz="UTC", **options):
    return build_streak(con, None, tz, as_of=as_of, **options)


@pytest.fixture
def five_days(store):
    # The 13th, 15th, 16th and 17th have 17 heartbeats a minute apart: 16 gaps of 60 s, 960 s.
    # The 14th has 15 heartbeats: 14 gaps, 840 s, which is not enough. So the 14th breaks it.
    for day, count in {13: 17, 14: 15, 15: 17, 16: 17, 17: 17}.items():
        store(day_run(day, count))


def test_each_day_with_what_its_gaps_add_up_to(con, five_days):
    result = streak_of(con, MIDNIGHT[17] + 12 * 3600)
    assert [(d.day.day, d.heartbeats, d.credited_s, d.counts) for d in result.days] == [
        (13, 17, 960.0, True),
        (14, 15, 840.0, False),
        (15, 17, 960.0, True),
        (16, 17, 960.0, True),
        (17, 17, 960.0, True),
    ]


def test_a_streak_stops_at_the_first_day_that_does_not_count(con, five_days):
    # Today (17th), the 16th and the 15th count. The 14th does not, so the 13th is not reached.
    result = streak_of(con, MIDNIGHT[17] + 12 * 3600)
    assert result.today == date(2023, 11, 17)
    assert result.length == 3


def test_yesterday_ends_the_streak_when_today_has_no_heartbeats_yet(con, five_days):
    # On the 18th nothing has happened yet. The 17th, 16th and 15th count, the 14th does not: 3.
    assert streak_of(con, MIDNIGHT[18] + 3600).length == 3


def test_two_days_without_a_counting_day_end_it(con, five_days):
    # On the 19th, the 18th (yesterday) has nothing, so it is 0.
    assert streak_of(con, MIDNIGHT[19] + 3600).length == 0


def test_a_streak_that_does_not_reach_today_or_yesterday_is_zero_even_with_older_days(con, store):
    store(day_run(14, 17))
    assert streak_of(con, MIDNIGHT[17] + 3600).length == 0


def test_the_threshold_is_900_seconds_to_the_nearest_second(con, store):
    # The 13th: 16 heartbeats, 15 gaps of 60 s, exactly 900. The 14th: 14 gaps of 60 and one of
    # 59.5, 899.5, which rounds to the even neighbour, 900. The 15th: 899.25 rounds to 899.
    store(day_run(13, 16))
    store(run_then(MIDNIGHT[14] + TEN_AM, 15, last_gap=59.5))
    store(run_then(MIDNIGHT[15] + TEN_AM, 15, last_gap=59.25))
    counts = [day.counts for day in streak_of(con, MIDNIGHT[15] + 3600).days]
    assert counts == [True, True, False]


def test_gaps_are_capped_at_the_timeout_before_they_add_up(con, store):
    # The 13th: 10 heartbeats 200 s apart, nine gaps capped at 120 s, 1,080 s: counts, though the
    # day spans 1,800 s. The 14th: 6 heartbeats 1,000 s apart, five gaps capped, 600 s: does not.
    store(run(MIDNIGHT[13] + TEN_AM, 10, step=200.0))
    store(run(MIDNIGHT[14] + TEN_AM, 6, step=1000.0))
    days = streak_of(con, MIDNIGHT[14] + 3600).days
    assert [(day.credited_s, day.counts) for day in days] == [(1080.0, True), (600.0, False)]


def test_browsing_and_a_missing_category_are_not_looked_at(con, store):
    store(day_run(15, 17, category="browsing"))
    store(day_run(16, 17, category=None))
    store(day_run(17, 17, category="debugging"))
    result = streak_of(con, MIDNIGHT[17] + 12 * 3600)
    # Only the 17th's heartbeats (any other category counts) make a day.
    assert [d.day.day for d in result.days] == [17]
    assert result.length == 1


def test_browser_editors_count_unless_they_are_excluded(con, store):
    store(day_run(17, 17, editor="Chrome"))
    now = MIDNIGHT[17] + 12 * 3600
    assert streak_of(con, now).length == 1
    excluded = streak_of(con, now, exclude_browser_time=True)
    assert (excluded.days, excluded.length) == ([], 0)


def test_the_zone_decides_where_a_day_ends(con, store):
    # 17 heartbeats a minute apart from 18:25Z to 18:41Z on the 14th, which is 23:55 to 00:11 in
    # Kolkata (UTC+5:30), across its midnight at 18:30Z. In UTC that is one day of 960 s and it
    # counts. In Kolkata it is the 14th with 5 heartbeats (240 s) and the 15th with 12 (660 s),
    # and neither counts. The minute across midnight is credited to neither day.
    start = MIDNIGHT[14] + 18 * 3600 + 25 * 60
    store(run(start, 17))
    now = start + 25 * 60  # 18:50Z, 00:20 on the 15th in Kolkata
    utc = streak_of(con, now)
    assert [(d.day.day, d.credited_s, d.counts) for d in utc.days] == [(14, 960.0, True)]
    assert utc.length == 1
    kolkata = streak_of(con, now, tz="Asia/Kolkata")
    assert [(d.day.day, d.heartbeats, d.credited_s, d.counts) for d in kolkata.days] == [
        (14, 5, 240.0, False),
        (15, 12, 660.0, False),
    ]
    assert (kolkata.today, kolkata.length) == (date(2023, 11, 15), 0)


def test_an_unknown_zone_is_an_error(con, five_days):
    with pytest.raises(ValueError, match="unknown time zone"):
        streak_of(con, MIDNIGHT[17], tz="Nowhere/City")


def test_a_database_with_no_heartbeats_has_no_subject(con):
    with pytest.raises(ValueError, match="pass --subject"):
        streak_of(con, MIDNIGHT[17])


class TestTheWalk:
    TODAY = date(2023, 11, 17)

    def back(self, *numbers):
        return {date.fromordinal(self.TODAY.toordinal() - n) for n in numbers}

    def test_today_counts_alone(self):
        assert streak_length(self.back(0), self.TODAY) == 1

    def test_yesterday_alone_counts_as_one(self):
        assert streak_length(self.back(1), self.TODAY) == 1

    def test_today_without_yesterday_is_not_joined_to_older_days(self):
        assert streak_length(self.back(0, 2, 3), self.TODAY) == 1

    def test_a_gap_ends_it(self):
        assert streak_length(self.back(0, 1, 2, 4, 5), self.TODAY) == 3

    def test_nothing_is_zero(self):
        assert streak_length(set(), self.TODAY) == 0

    def test_the_longest_streak_is_a_thousand_days_with_today_and_999_without(self):
        # The walk stops at `back = 1000`: row 1000 is added from row 999 and nothing past it.
        every_day = self.back(*range(0, 1200))
        assert streak_length(every_day, self.TODAY) == STREAK_MAX_DAYS
        assert streak_length(every_day - self.back(0), self.TODAY) == STREAK_MAX_DAYS - 1
