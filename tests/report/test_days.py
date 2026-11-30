"""The `days` part of the report: credit per day, active days and the streak (T069).

All times are UTC on 2023 days, so a streak counted by the clock (2026 when this was written)
would be meaningless. The subject has:
  10 Nov: 10 heartbeats 100 s apart, 9 gaps of 100 s = 900 s, which reaches the streak's 900 s.
  11 Nov: nothing.
  12 Nov and 13 Nov: the same as the 10th, 900 s each.
  14 Nov: 3 heartbeats at 09:00:00, 09:01:40 and 09:03:20, 2 gaps of 100 s = 200 s, which does not.
The last heartbeat is on the 14th, so the report counts the streak as of that day: the 14th does
not count, the 13th and the 12th do, the 11th does not, so the streak is 2, and 3 days are active.
Counted as of the 16th or the 15th it would be 0 (yesterday is empty, or is the 14th, which does
not count); as of the 13th, 2 (the 13th and the 12th, and the 11th breaks it); as of the 10th, 1.
"""

import json
import time
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect
from jsondoc import unwrap

runner = CliRunner(env={"COLUMNS": "200"})


def epoch(day, clock="09:00:00"):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, day, hour, minute, second, tzinfo=UTC).timestamp()


def beat(moment):
    entity = "/src/app.py"
    return {"time": moment, "entity": entity, "type": "file", "category": "coding", "project": "p"}


def full_day(day):
    return [beat(epoch(day) + 100 * i) for i in range(10)]


LAST = epoch(14) + 200
BEATS = [
    *full_day(10),
    *full_day(12),
    *full_day(13),
    *[beat(epoch(14) + 100 * i) for i in range(3)],
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("days")
    export = folder / "beats.json"
    export.write_text(json.dumps(BEATS), encoding="utf-8")
    path = folder / "days.duckdb"
    result = runner.invoke(app, ["import", str(export), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def days_of(db, **options):
    with connect(db, read_only=True) as con:
        return as_dict(build_report(con, None, EngineParams(), **options))["days"]


def test_the_streak_is_counted_as_of_the_last_heartbeat_by_default(db):
    days = days_of(db)
    assert (days["as_of_day"], days["streak"], days["active_days"]) == ("2023-11-14", 2, 3)
    assert [(d["day"], d["heartbeats"], d["credited_s"], d["counts"]) for d in days["days"]] == [
        ("2023-11-10", 10, 900.0, True),
        ("2023-11-12", 10, 900.0, True),
        ("2023-11-13", 10, 900.0, True),
        ("2023-11-14", 3, 200.0, False),
    ]


def test_the_default_does_not_depend_on_the_clock(db):
    by_the_clock = days_of(db, as_of=time.time())
    assert (by_the_clock["streak"], by_the_clock["active_days"]) == (0, 3)
    assert days_of(db)["streak"] == 2


@pytest.mark.parametrize(("day", "streak"), [(16, 0), (15, 0), (14, 2), (13, 2), (10, 1)])
def test_a_streak_as_of_a_day_asked_for(db, day, streak):
    """A streak is the counting days in a row ending today or yesterday: the 14th (today does not
    count, yesterday and the day before do) and the 13th give 2, the 10th gives 1 (the 9th is
    empty), and the 15th and 16th give 0 because yesterday is not a counting day."""
    assert days_of(db, as_of=epoch(day, "12:00:00"))["streak"] == streak


def test_the_part_is_the_days_command_plus_the_active_days(db):
    days = days_of(db)
    result = runner.invoke(app, ["days", "--as-of", str(LAST), "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    printed = unwrap(result.output)
    assert {k: v for k, v in days.items() if k != "active_days"} == printed


def test_the_zone_moves_the_days(db):
    """09:00 UTC is 14:30 in Kolkata, 22:30 the evening before in Honolulu."""
    with connect(db, read_only=True) as con:
        honolulu = as_dict(build_report(con, None, EngineParams(tz="Pacific/Honolulu")))["days"]
    assert honolulu["tz"] == "Pacific/Honolulu"
    assert honolulu["days"][0]["day"] == "2023-11-09"
