"""`heartline gaps` through the CLI, on the synthetic day of docs/examples/synthetic-day.json.

Ten gaps of 30, 30, 30, 300, 30, 1,200, 600, 600, 10,800 and 30 s (tests/sessions/test_gaps.py
works the engine numbers out).
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})
SOURCE = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("gaps") / "gaps.duckdb"
    result = runner.invoke(app, ["import", str(SOURCE), "--subject", "demo", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def gaps(db, *args):
    return runner.invoke(app, ["gaps", *args, "--db", str(db)])


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


def test_the_histogram_has_every_bin(db):
    result = gaps(db)
    assert result.exit_code == 0, result.output
    assert "subject demo, 10 gaps between heartbeats" in result.output
    rows = table_rows(result.output)
    assert rows[0] == ["gap", "gaps", "share", "gap seconds"]
    assert rows[1:15] == [
        ["0 s", "0", "0.0%", "0.000"],
        ["(0, 1] s", "0", "0.0%", "0.000"],
        ["(1, 5] s", "0", "0.0%", "0.000"],
        ["(5, 15] s", "0", "0.0%", "0.000"],
        ["(15, 30] s", "5", "50.0%", "150.000"],
        ["(30, 60] s", "0", "0.0%", "0.000"],
        ["(60, 120] s", "0", "0.0%", "0.000"],
        ["(120, 300] s", "1", "10.0%", "300.000"],
        ["(300, 600] s", "2", "20.0%", "1200.000"],
        ["(600, 900] s", "0", "0.0%", "0.000"],
        ["(900, 1800] s", "1", "10.0%", "1200.000"],
        ["(1800, 3600] s", "0", "0.0%", "0.000"],
        ["(3600, 10800] s", "1", "10.0%", "10800.000"],
        ["> 10800 s", "0", "0.0%", "0.000"],
    ]


def test_the_longest_gaps_and_the_engines(db):
    rows = table_rows(gaps(db, "--top", "2").output)
    assert rows[15] == ["#", "start", "end", "gap s", "project before", "project after"]
    assert rows[16:18] == [
        ["1", "2023-11-14 09:47:00", "2023-11-14 12:47:00", "10800.000", "demo", "demo"],
        ["2", "2023-11-14 09:07:00", "2023-11-14 09:27:00", "1200.000", "demo", "demo"],
    ]
    assert rows[18] == ["engine", "timeout s", "gaps", "at or above", "short of full", "lost s"]
    assert rows[19:22] == [
        ["hackatime (reference-sql)", "120", "10", "5 (50.0%)", "5", "12900.000"],
        ["wakatime (documented)", "900", "10", "2 (20.0%)", "2", "12000.000"],
        ["wakapi (reference-code)", "600", "10", "4 (40.0%)", "4", "13200.000"],
    ]


def test_one_heartbeat_has_no_gaps_and_no_table_of_the_longest(tmp_path):
    source = tmp_path / "one.json"
    source.write_text(json.dumps([{"time": 1_700_000_000.5, "entity": "/a.py"}]), encoding="utf-8")
    path = tmp_path / "one.duckdb"
    assert runner.invoke(app, ["import", str(source), "--db", str(path)]).exit_code == 0
    result = gaps(path)
    assert result.exit_code == 0, result.output
    assert "0 gaps between heartbeats" in result.output
    assert "longest gaps" not in result.output
    assert ["#", "start", "end", "gap s", "project before", "project after"] not in table_rows(
        result.output
    )
    assert json.loads(gaps(path, "--json").output)["longest"] == []


def test_json(db):
    data = json.loads(gaps(db, "--top", "1", "--json").output)
    assert (data["subject"], data["gaps"]) == ("demo", 10)
    assert data["bins"][4] == {
        "low_s": 15,
        "high_s": 30,
        "gaps": 5,
        "seconds": 150.0,
        "share": 0.5,
    }
    assert data["bins"][0]["low_s"] is None
    assert data["bins"][-1]["high_s"] is None
    assert data["longest"] == [
        {
            "start": 1_699_952_400 + 2820,
            "end": 1_699_952_400 + 13_620,
            "gap_s": 10_800.0,
            "project_before": "demo",
            "project_after": "demo",
        }
    ]
    assert data["engines"][0] == {
        "engine": "hackatime",
        "fidelity": "reference-sql",
        "timeout_s": 120.0,
        "gaps": 10,
        "at_or_above": 5,
        "at_or_above_share": 0.5,
        "short_of_full": 5,
        "lost_s": 12_900.0,
    }


def test_engines_and_a_timeout_can_be_chosen(db):
    data = json.loads(
        gaps(db, "--engine", "hackatime", "--timeout", "600", "--json", "--top", "1").output
    )
    # At 600 s Hackatime cuts only the gaps above it: 1,200 -> 600 and 10,800 -> 600, 10,800 s.
    # The two gaps of exactly 600 s are at or above it and credited in full.
    (engine,) = data["engines"]
    assert (engine["at_or_above"], engine["short_of_full"], engine["lost_s"]) == (4, 2, 10_800.0)


def test_times_are_shown_in_the_zone(db):
    rows = table_rows(gaps(db, "--tz", "Asia/Kolkata", "--top", "1").output)
    assert rows[16][1:3] == ["2023-11-14 15:17:00", "2023-11-14 18:17:00"]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--engine", "nope"], "unknown engine 'nope'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
        (["--scope", "nope"], "unknown scope 'nope'"),
        (["--subject", "you"], "no heartbeats for subject 'you'"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one(db, args, message):
    result = gaps(db, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output
