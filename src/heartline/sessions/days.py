"""Local days and the streak: a port of Hackatime's `daily_streaks_for_users`.

Ported from `daily_streaks_for_users`, `streak_day_sql`, `STREAK_DAY_CONDITION`,
`STREAK_DAY_SECONDS` and `STREAK_MAX_DAYS` in app/models/concerns/heartbeatable.rb of
github.com/hackclub/hackatime at commit 64955ee0023d0b95538f6d305b00cd0cd9188874.
Copyright (c) 2026 Hack Club, MIT License.

A local day counts when its heartbeats' capped gaps add up to at least 15 minutes, to the nearest
whole second. That sum is the one `group_by=("day",)` computes, since a gap is measured inside a
day only, so the days come from the Hackatime engine under the `streak_days` scope: not
`browsing`, a valid timestamp, and optionally not a browser. The streak is the number of counting
days in a row ending today if today counts, and yesterday if it does not, and at most 1,000.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import duckdb

from heartline.durations.base import DAY, EngineParams, server_integer
from heartline.durations.hackatime import Hackatime
from heartline.durations.report import resolve_subject, subject_relation

STREAK_DAY_SECONDS = 15 * 60  # `STREAK_DAY_SECONDS`
STREAK_MAX_DAYS = 1000  # `STREAK_MAX_DAYS`, in the walk: it stops after `back` reaches this


@dataclass(frozen=True)
class Day:
    day: date  # the local calendar day
    heartbeats: int
    credited_s: float  # capped gaps inside the day, the first heartbeat of the day earns 0
    counts: bool  # whether the day reaches `STREAK_DAY_SECONDS`


@dataclass(frozen=True)
class Streak:
    subject: str
    tz: str
    today: date  # the local day of `as_of`
    days: list[Day]  # every local day with a heartbeat that counts toward streaks, oldest first
    length: int


def local_date(epoch_s: float, tz: str) -> date:
    return datetime.fromtimestamp(epoch_s, ZoneInfo(tz)).date()


def daily_credits(
    con: duckdb.DuckDBPyConnection, relation: str, tz: str, exclude_browser_time: bool = False
) -> list[Day]:
    """Each local day with a heartbeat the streak looks at, with what its gaps add up to."""
    scope = "streak_days_without_browsers" if exclude_browser_time else "streak_days"
    params = EngineParams(group_by=(DAY,), tz=tz, scope=scope)
    credits = Hackatime().credits(con, relation, params)
    rows = credits.aggregate('"day", count(*), coalesce(sum(credit_s), 0.0)', '"day"')
    return [
        Day(day, count, total, server_integer(total) >= STREAK_DAY_SECONDS)
        for day, count, total in rows.order('"day"').fetchall()
    ]


def streak_length(counting_days: set[date], today: date) -> int:
    """The Ruby walk: yesterday back until a day that does not count, plus today if it counts.

    `back` is 0 for today. The walk adds a row for the day before each counting day and always for
    the day before today, and stops at `back = STREAK_MAX_DAYS`, so the longest streak is 999 days
    plus today. Rows are 0 to `first`, the first day from yesterday that does not count.
    """
    first = next(
        (
            back
            for back in range(1, STREAK_MAX_DAYS)
            if today - timedelta(days=back) not in counting_days
        ),
        STREAK_MAX_DAYS,
    )
    return first - 1 + (today in counting_days)


def build_streak(
    con: duckdb.DuckDBPyConnection,
    subject: str | None,
    tz: str,
    exclude_browser_time: bool = False,
    as_of: float | None = None,
) -> Streak:
    """Raises ValueError for a subject that cannot be chosen or a time zone that does not exist."""
    subject = resolve_subject(con, subject)
    with subject_relation(con, subject) as relation:
        days = daily_credits(con, relation, tz, exclude_browser_time)
    today = local_date(time.time() if as_of is None else as_of, tz)
    counting = {day.day for day in days if day.counts}
    return Streak(subject, tz, today, days, streak_length(counting, today))


def as_dict(streak: Streak) -> dict:
    """The JSON of `heartline days --json`: every day, newest last, and the streak as of a day."""
    return {
        "subject": streak.subject,
        "tz": streak.tz,
        "as_of_day": str(streak.today),
        "streak": streak.length,
        "days": [
            {
                "day": str(day.day),
                "heartbeats": day.heartbeats,
                "credited_s": day.credited_s,
                "counts": day.counts,
            }
            for day in streak.days
        ],
    }
