"""`heartline days` through the CLI, on a file with the days of tests/sessions/test_days.py."""

import json

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})

# Midnight UTC of the 13th to the 17th of November 2023 (see tests/sessions/test_days.py).
MIDNIGHT = {day: 1_699_920_000 + (day - 14) * 86_400 for day in range(13, 18)}
# Heartbeats a minute apart from 10:00. 17 of them earn 960 s, 15 earn 840 s.
HEARTBEATS = {13: 17, 14: 15, 15: 17, 16: 17, 17: 17}
AS_OF = "2023-11-17T12:00:00"


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("days")
    rows = [
        {
            "time": MIDNIGHT[day] + 36_000 + 60 * n,
            "entity": "/a.py",
            "type": "file",
            "category": "coding",
        }
        for day, count in HEARTBEATS.items()
        for n in range(count)
    ]
    source = folder / "heartbeats.json"
    source.write_text(json.dumps(rows))
    path = folder / "days.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def days(db, *args):
    return runner.invoke(app, ["days", *args, "--db", str(db)])


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


def test_each_day_and_the_streak(db):
    result = days(db, "--as-of", AS_OF)
    assert result.exit_code == 0, result.output
    rows = table_rows(result.output)
    assert ["2023-11-17", "17", "960.000", "yes"] in rows
    assert ["2023-11-14", "15", "840.000", "no"] in rows
    assert "Streak as of 2023-11-17: 3 days." in result.output
    assert "subject me, days in UTC" in result.output


def test_the_newest_day_is_listed_first(db):
    rows = [row[0] for row in table_rows(days(db, "--as-of", AS_OF).output)[1:]]
    assert rows == ["2023-11-17", "2023-11-16", "2023-11-15", "2023-11-14", "2023-11-13"]


def test_limit_shows_the_most_recent_days_and_says_what_is_left(db):
    result = days(db, "--as-of", AS_OF, "--limit", "2")
    assert [row[0] for row in table_rows(result.output)[1:]] == ["2023-11-17", "2023-11-16"]
    assert "3 older days" in result.output


def test_the_zone_moves_the_days(db):
    # In Kolkata (UTC+5:30) 10:00Z is 15:30 the same day, so the days are the same dates. As of
    # 20:00Z on the 17th it is 01:30 on the 18th there: today is the 18th, which has nothing, and
    # the streak is the 17th, 16th and 15th.
    result = days(db, "--tz", "Asia/Kolkata", "--as-of", "2023-11-17T20:00:00")
    assert "Streak as of 2023-11-18: 3 days." in result.output
    assert "days in Asia/Kolkata" in result.output


def test_json(db):
    result = days(db, "--as-of", AS_OF, "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert (data["subject"], data["tz"], data["as_of_day"], data["streak"]) == (
        "me",
        "UTC",
        "2023-11-17",
        3,
    )
    assert data["days"][1] == {
        "day": "2023-11-14",
        "heartbeats": 15,
        "credited_s": 840.0,
        "counts": False,
    }


def test_the_rule_is_printed(db):
    flat = " ".join(days(db, "--as-of", AS_OF).output.split())
    assert "add up to 900 s or more, to the nearest second" in flat
    assert "at most 1000" in flat


def test_an_unknown_zone_is_a_user_error(db):
    result = days(db, "--tz", "Nowhere/City")
    assert result.exit_code == 1
    assert "unknown time zone 'Nowhere/City'" in result.output


def test_a_missing_database_is_a_user_error(tmp_path):
    result = days(tmp_path / "nope.duckdb")
    assert result.exit_code != 0
