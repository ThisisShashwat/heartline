"""Hackatime's `durations_by_day`: non-AI seconds in total and AI seconds for each 24 hour slice.

Ported from `durations_by_day` in app/models/concerns/heartbeatable.rb of
github.com/hackclub/hackatime at commit 64955ee0023d0b95538f6d305b00cd0cd9188874.
Copyright (c) 2026 Hack Club, MIT License.

This is not the per-day grouping of `group_by=("day",)`, which cuts at local midnight. These days
are slices of 86,400 seconds counted from the start of the range, and the AI seconds are split by
slice while the other seconds are one total. A gap belongs to the heartbeat that ends it. Two things
the query does that a reader may not expect, both kept: a heartbeat with no category is in neither
column, so its gap is lost, and when the range is a whole number of days a heartbeat exactly at its
end falls in a slice that has no column, so an AI gap ending there is lost too.
"""

import math
from importlib.resources import files
from typing import NamedTuple

import duckdb

from heartline.durations.scoped import double, quote_identifier
from heartline.durations.scopes import VALID_TIMESTAMPS

# `DURATION_MAX_DAYS`. tests/durations/test_by_day.py compares it with the Ruby.
MAX_DAYS = 7
DAY_SECONDS = 86_400
HACKATIME_TIMEOUT_S = 120.0


class ByDay(NamedTuple):
    other_s: float  # seconds of every gap that is not AI coding, over the whole range
    ai_s: tuple[float, ...]  # AI coding seconds for each 24 hour slice, one per day of the range


def durations_by_day(
    con: duckdb.DuckDBPyConnection,
    relation: str,
    start: float,
    end: float,
    timeout_s: float = HACKATIME_TIMEOUT_S,
) -> ByDay:
    """The seconds Hackatime credits in `[start, end]` (both ends in) for one subject's heartbeats.

    Raises ValueError for a range of more than 7 days (`days = ceil(length / 86400)`) or one that
    ends before it starts. `relation` is a table or view with `seq`, `time` and `category`. With no
    heartbeat in range the result is zeros, where the query returns no row.
    """
    if end < start:
        raise ValueError(f"the range ends before it starts: {start} to {end}")
    days = math.ceil((end - start) / DAY_SECONDS)
    if days > MAX_DAYS:
        raise ValueError(f"range spans more than {MAX_DAYS} days")
    template = files("heartline.durations").joinpath("sql/hackatime_by_day.sql").read_text("utf-8")
    sql = template.format(
        relation=quote_identifier(relation),
        range_begin=double(start),
        range_end=double(end),
        timeout=double(timeout_s),
        valid=VALID_TIMESTAMPS,
    )
    other, *ai = con.execute(sql).fetchall()[0]
    return ByDay(other, tuple(ai[:days]))
