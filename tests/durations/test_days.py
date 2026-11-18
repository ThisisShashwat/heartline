"""Grouping by the local day (`group_by=("day",)`), as Hackatime's `daily_durations` does.

A gap is measured between two heartbeats of the same local day only, so the gap that crosses
midnight earns nothing. Goldens are hand-computed in Asia/Kolkata (UTC+5:30, no daylight saving);
the Hypothesis property compares with a spec that finds the day with Python's own `zoneinfo`.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from durations.spec import BARE, grouped_rows, spec_grouped_credits
from factories import KOLKATA, KOLKATA_MIDNIGHT, TIMEOUTS, ZONES, heartbeat, heartbeat_lists
from heartline.durations.base import EngineParams
from heartline.durations.hackatime import Hackatime
from heartline.durations.wakatime import WakaTime

ENGINE = Hackatime()


def around_midnight(*offsets):
    """Heartbeats `offsets` seconds from Kolkata midnight, each with its own entity."""
    return [
        heartbeat(time=KOLKATA_MIDNIGHT + at, entity=f"/f{n}.py") for n, at in enumerate(offsets)
    ]


def test_a_gap_across_local_midnight_earns_nothing(load, shared):
    # At -60, -30, +30 and +90 s from Kolkata midnight: two heartbeats on 14 November and two on
    # the 15th. Inside each day the gaps are 30 and 60. The 60 s gap across midnight belongs to
    # neither day. Total 30 + 60 = 90, where the ungrouped chain gives 30 + 60 + 60 = 150.
    s = load(around_midnight(-60, -30, 30, 90))
    params = EngineParams(group_by=("day",), tz=KOLKATA)
    credits = ENGINE.credits(shared, "heartbeats", params)
    assert grouped_rows(credits, "day") == [
        (date(2023, 11, 14), s[0], None, None, 0.0, "first"),
        (date(2023, 11, 14), s[1], s[0], 30.0, 30.0, "joined"),
        (date(2023, 11, 15), s[2], None, None, 0.0, "first"),
        (date(2023, 11, 15), s[3], s[2], 60.0, 60.0, "joined"),
    ]


def test_the_same_heartbeats_are_one_day_in_utc(load, shared):
    # 18:29:00 to 18:31:30 UTC is one UTC day: the chain 30, 60, 60 earns 150 and the day is the
    # 14th.
    s = load(around_midnight(-60, -30, 30, 90))
    credits = ENGINE.credits(shared, "heartbeats", EngineParams(group_by=("day",)))
    rows = grouped_rows(credits, "day")
    assert {row[0] for row in rows} == {date(2023, 11, 14)}
    assert sum(row[4] for row in rows) == 150.0
    assert [row[1] for row in rows] == s


def test_the_day_comes_first_when_grouping_by_more_than_one_column(load, shared):
    s = load(around_midnight(-60, 30))
    params = EngineParams(group_by=("day", "project"), tz=KOLKATA)
    credits = ENGINE.credits(shared, "heartbeats", params)
    assert tuple(credits.columns)[:2] == ("day", "project")
    assert grouped_rows(credits, "day", "project") == [
        (date(2023, 11, 14), "demo", s[0], None, None, 0.0, "first"),
        (date(2023, 11, 15), "demo", s[1], None, None, 0.0, "first"),
    ]


def test_wakatime_groups_by_day_too(load, shared):
    # The same four heartbeats: 30 and 60 s inside the two days, both within 900 s.
    load(around_midnight(-60, -30, 30, 90))
    credits = WakaTime().credits(shared, "heartbeats", EngineParams(group_by=("day",), tz=KOLKATA))
    assert credits.aggregate("sum(credit_s)").fetchall() == [(90.0,)]


@pytest.mark.parametrize("zone", ["Nowhere/City", "", "../etc/passwd", "UTC'; DROP TABLE x; --"])
def test_an_unknown_zone_is_refused_when_grouping_by_day(zone):
    with pytest.raises(ValueError, match="unknown time zone"):
        EngineParams(group_by=("day",), tz=zone)


def test_the_zone_is_only_looked_at_for_the_day_group():
    params = EngineParams(tz="Nowhere/City")  # no day group, so the zone is never used
    assert params.tz == "Nowhere/City"


def local_day(time, zone):
    return datetime.fromtimestamp(time, UTC).astimezone(ZoneInfo(zone)).date()


@given(
    rows=heartbeat_lists(),
    zone=st.sampled_from(ZONES),
    timeout=TIMEOUTS,
    shift=st.integers(-250 * 86_400, 100 * 86_400),
)
def test_day_groups_equal_the_spec_over_a_year_of_daylight_saving(
    load_bare, shared, rows, zone, timeout, shift
):
    # Shifting by whole seconds keeps the times dyadic and spreads them from March 2023 to
    # February 2024, over the daylight saving changes of New York and Auckland.
    load_bare([row.model_copy(update={"time": row.time + shift}) for row in rows])
    params = EngineParams(timeout_s=timeout, group_by=("day",), tz=zone)
    credits = ENGINE.credits(shared, BARE, params)
    stored = shared.execute(f"SELECT seq, time FROM {BARE}").fetchall()
    keyed = [(seq, time, local_day(time, zone)) for seq, time in stored]
    assert grouped_rows(credits, "day") == spec_grouped_credits(keyed, timeout)
