"""The heartbeats of a window for a timeline, thinned to a bound (T047).

A dashboard cannot draw a million points, so a window with more heartbeats than `limit` comes back
as time buckets instead, never more than `limit` of them. The buckets are aligned to multiples of
their width, and the width is one of 1, 2 or 5 times a power of ten, so that panning or zooming a
little keeps most boundaries where they were and the counts of a bucket do not change when its
neighbour comes into view.
"""

import math
from typing import NamedTuple

import duckdb

from heartline.durations.base import EngineParams
from heartline.durations.scoped import double, scoped_rows
from heartline.model.vocab import Category

MIN_LIMIT = 4  # the width aims at `limit` - 3 buckets (bucket_width), so it needs at least one
POINT_COLUMNS = ("seq", "time", "category", "type", "entity", "project", "language", "editor")
STEPS = (1, 2, 5)  # of a power of ten; 10 is the next power's 1
MIN_WIDTH_S = 1e-6  # above the resolution of a float epoch time (about 2.4e-7 s)


class Point(NamedTuple):
    seq: int
    time: float
    category: str | None
    type: str | None
    entity: str | None
    project: str | None
    language: str | None
    editor: str | None
    is_write: bool | None


class Bucket(NamedTuple):
    start: float  # a multiple of the timeline's `bucket_s`
    end: float  # `start` plus `bucket_s`, not included
    heartbeats: int
    ai_coding: int  # of them, with the category `ai coding`
    writes: int  # of them, with `is_write` true


class Timeline(NamedTuple):
    total: int  # heartbeats in the window, whether or not they are all returned
    first: float | None  # the earliest and latest of them, None when there are none
    last: float | None
    bucket_s: float | None  # the width of a bucket, None when the points themselves are returned
    points: list[Point]  # every heartbeat in time order when `total` is at most the limit
    buckets: list[Bucket]  # else the non-empty buckets, in time order


def build_timeline(
    con: duckdb.DuckDBPyConnection, relation: str, params: EngineParams, limit: int
) -> Timeline:
    """The heartbeats of `relation` narrowed by the scope and the window of `params`, as points
    when there are at most `limit` of them and as at most `limit` buckets otherwise.

    Raises ValueError for a limit under `MIN_LIMIT` or a scope that does not exist.
    """
    if limit < MIN_LIMIT:
        raise ValueError(f"limit must be at least {MIN_LIMIT}, got {limit}")
    narrowed = scoped_rows(relation, params)
    total, first, last = con.execute(
        f"SELECT count(*), min(time), max(time) FROM ({narrowed})"
    ).fetchone()
    if total <= limit:
        return Timeline(total, first, last, None, _points(con, narrowed), [])
    width = bucket_width(last - first, limit)
    return Timeline(total, first, last, width, [], _buckets(con, narrowed, width))


def bucket_width(span_s: float, limit: int) -> float:
    """The smallest 1, 2 or 5 times a power of ten, and at least a microsecond, at which a span of
    `span_s` seconds is `limit` - 3 widths or fewer. A span of `d` widths touches at most
    ceil(`d`) + 1 aligned buckets, so at most `limit` - 2, which leaves two of `limit` in hand for
    the rounding of `time / width` at a boundary (a float epoch time over a microsecond width is
    past 2^50, where it has no fraction left)."""
    needed = max(span_s / (limit - 3), MIN_WIDTH_S)
    exponent = math.floor(math.log10(needed))
    for step in STEPS:
        width = round(step * 10.0**exponent, 9)
        if width >= needed:
            return width
    return round(10.0 ** (exponent + 1), 9)


def _points(con: duckdb.DuckDBPyConnection, narrowed: str) -> list[Point]:
    columns = ", ".join((*POINT_COLUMNS, "is_write"))
    rows = con.execute(f"SELECT {columns} FROM ({narrowed}) ORDER BY time, seq").fetchall()
    return [Point(*row) for row in rows]


def _buckets(con: duckdb.DuckDBPyConnection, narrowed: str, width: float) -> list[Bucket]:
    step = double(width)
    rows = con.execute(
        f"SELECT floor(time / {step}) * {step} AS start, count(*), "
        f"count(*) FILTER (WHERE category = '{Category.AI_CODING}'), "
        f"count(*) FILTER (WHERE is_write) "
        f"FROM ({narrowed}) GROUP BY start ORDER BY start"
    ).fetchall()
    return [Bucket(start, start + width, *counts) for start, *counts in rows]
