"""Credited seconds by local day and hour (T069).

Six heartbeats (UTC):
  14 Nov 09:00:00, 09:00:50, 09:59:50, 10:00:10   then   15 Nov 23:59:50   then   16 Nov 00:00:20.
Hackatime's credit, which goes to the heartbeat that ends each gap:
  09:00:00 first, 0.   09:00:50 gap 50 -> 50.   09:59:50 gap 3,540 -> capped at 120.
  10:00:10 gap 20 -> 20.   15 Nov 23:59:50 gap 100,780 -> capped at 120.   16 Nov 00:00:20 gap 30.
In UTC the cells are (14 Nov, 9) 50 + 120 = 170, (14 Nov, 10) 20, (15 Nov, 23) 120 and (16 Nov, 0)
30: 340 s in all. In Kolkata (UTC+5:30) the same heartbeats are at 14:30:00, 14:30:50, 15:29:50 and
15:30:10 on the 14th, then 05:29:50 and 05:30:20 on the 16th, so the cells are (14 Nov, 14) 50,
(14 Nov, 15) 120 + 20 = 140 and (16 Nov, 5) 120 + 30 = 150: the same 340 s in other cells.
WakaTime (900 s) drops the gaps of 3,540 s and 100,780 s: (14 Nov, 9) 50, (14 Nov, 10) 20 and
(16 Nov, 0) 30, 100 s in all.
"""

from datetime import UTC, date, datetime

import pytest

from factories import heartbeat
from heartline.durations.base import EngineParams
from heartline.sessions.rhythm import Cell, as_dict, build_rhythm


def epoch(day, clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, day, hour, minute, second, tzinfo=UTC).timestamp()


CLOCKS = [
    *[(14, "09:00:00"), (14, "09:00:50"), (14, "09:59:50"), (14, "10:00:10")],
    *[(15, "23:59:50"), (16, "00:00:20")],
]


@pytest.fixture
def loaded(store):
    store([heartbeat(time=epoch(d, c), entity=f"/f{n}.py") for n, (d, c) in enumerate(CLOCKS)])


def cells(con, engine="hackatime", **params):
    rhythm = build_rhythm(con, "me", engine, EngineParams(**params))
    return [(c.day.day, c.hour, c.credited_s) for c in rhythm.cells], rhythm


def test_utc_cells_and_their_total(con, loaded):
    found, rhythm = cells(con)
    assert found == [(14, 9, 170.0), (14, 10, 20.0), (15, 23, 120.0), (16, 0, 30.0)]
    assert (rhythm.total_s, rhythm.engine, rhythm.tz) == (340.0, "hackatime", "UTC")


def test_the_cells_are_dates_and_hours_in_the_zone(con, loaded):
    found, rhythm = cells(con, tz="Asia/Kolkata")
    assert found == [(14, 14, 50.0), (14, 15, 140.0), (16, 5, 150.0)]
    assert rhythm.total_s == 340.0  # the same time in other cells
    assert rhythm.cells[0] == Cell(date(2023, 11, 14), 14, 50.0)


def test_another_engine_credits_other_cells(con, loaded):
    found, rhythm = cells(con, "wakatime")
    assert found == [(14, 9, 50.0), (14, 10, 20.0), (16, 0, 30.0)]
    assert rhythm.total_s == 100.0


def test_a_window_is_applied_before_the_credit_is_worked_out(con, loaded):
    """From 10:00:00 the first heartbeat is 10:00:10, which earns nothing."""
    found, _ = cells(con, window=(epoch(14, "10:00:00"), float("inf")))
    assert found == [(15, 23, 120.0), (16, 0, 30.0)]


def test_the_total_is_the_engines_total(con, loaded):
    from heartline.durations.registry import get_engine
    from heartline.durations.report import subject_relation

    with subject_relation(con, "me") as relation:
        credits = get_engine("hackatime").credits(con, relation, EngineParams())
        ((total,),) = credits.aggregate("sum(credit_s)").fetchall()
    assert cells(con)[1].total_s == total


def test_the_json_has_the_days_as_text(con, loaded):
    data = as_dict(build_rhythm(con, "me", "hackatime", EngineParams()))
    assert data["cells"][0] == {"day": "2023-11-14", "hour": 9, "credited_s": 170.0}
    assert list(data) == ["subject", "engine", "tz", "total_s", "cells"]


def test_an_unknown_zone_engine_or_subject_is_a_value_error(con, loaded):
    with pytest.raises(ValueError, match="Mars"):
        build_rhythm(con, "me", "hackatime", EngineParams(tz="Mars/Olympus"))
    with pytest.raises(ValueError, match="engine"):
        build_rhythm(con, "me", "nope", EngineParams())
    with pytest.raises(ValueError, match="subject"):
        build_rhythm(con, "you", "hackatime", EngineParams())
