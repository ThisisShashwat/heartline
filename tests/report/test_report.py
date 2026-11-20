"""The whole report: its parts, that it does not depend on the clock, and the source it shares with
`heartline inspect stats` (T069). The data is the synthetic day (docs/examples): 11 heartbeats on
14 November 2023 from 09:00:00 to 12:47:30 UTC.
"""

import json
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import Report, as_dict
from heartline.store.connect import connect

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
LAST_BEAT = 1699966050.0  # 12:47:30 UTC, the day's last heartbeat
runner = CliRunner(env={"COLUMNS": "200"})

PARTS = [
    *["schema", "subject", "source", "window", "hours", "days", "projects"],
    *["sessions", "gaps", "flags", "rhythm", "limits"],
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("whole") / "day.duckdb"
    result = runner.invoke(app, ["import", str(DAY), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def built(db, **options):
    with connect(db, read_only=True) as con:
        return build_report(con, None, EngineParams(), **options)


def test_the_report_has_every_part_in_the_planned_order(db):
    assert list(as_dict(built(db))) == PARTS


def test_the_json_validates_back_into_the_same_report(db):
    report = built(db)
    assert Report.model_validate(as_dict(report)) == report


def test_the_same_data_gives_the_same_bytes_whatever_the_clock_says(db, monkeypatch):
    first = json.dumps(as_dict(built(db)), sort_keys=True)
    monkeypatch.setattr(time, "time", lambda: 4_000_000_000.0)  # the year 2096
    assert json.dumps(as_dict(built(db)), sort_keys=True) == first


def test_the_source_and_window_agree_with_inspect_stats(db):
    result = runner.invoke(app, ["inspect", "stats", "--subject", "me", "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    stats = json.loads(result.output)
    data = as_dict(built(db))
    assert data["source"]["rows"] == stats["rows"] == 11
    assert data["source"]["formats"] == stats["counts"]["source_format"]
    assert (data["window"]["first"], data["window"]["last"]) == (stats["first"], stats["last"])
    assert data["window"]["last"] == LAST_BEAT


def test_the_synthetic_day_is_one_import_of_eleven_rows_and_not_synthetic(db):
    source = as_dict(built(db))["source"]
    assert (source["imports"], source["rows_read"], source["rows_inserted"]) == (1, 11, 11)
    assert (source["rows_duplicate"], source["rows_rejected"], source["rejects"]) == (0, 0, [])
    assert (source["synthetic"], source["synthetic_notes"]) == (False, [])


@pytest.mark.parametrize(
    ("params", "message"),
    [
        (EngineParams(scope="nope"), "unknown scope 'nope'"),
        (EngineParams(tz="Mars/Olympus"), "Mars/Olympus"),
    ],
)
def test_a_wrong_scope_or_zone_is_a_value_error(db, params, message):
    with connect(db, read_only=True) as con, pytest.raises(ValueError, match=message):
        build_report(con, None, params)
