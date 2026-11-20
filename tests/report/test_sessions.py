"""The `sessions` part of the report: count, wall time, length quantiles, the longest (T069).

Twelve heartbeats on 14 November 2023 (UTC) in four sessions (the default threshold is 900 s and
the gaps between sessions are over 900 s):
  S0 09:00:00, 09:00:30, 09:01:00   wall 60 s,  gaps 30 + 30
  S1 10:00:00, 10:01:00, 10:02:00   wall 120 s, gaps 60 + 60
  S2 11:00:00, 11:02:30, 11:05:00   wall 300 s, gaps 150 + 150
  S3 12:00:00, 12:05:00, 12:10:00   wall 600 s, gaps 300 + 300

Hackatime (120 s cap) credits inside the sessions 60, 120, 120 + 120 = 240 and 120 + 120 = 240,
660 s in all, and the gap into each of S1, S2 and S3 (3,540 s, capped at 120) lies between
sessions: 3 x 120 = 360 s, so 1,020 s in total. WakaTime (900 s) credits inside 60, 120, 300 and
600 = 1,080 s and nothing between (each gap between sessions is over 900 s). Wakapi (600 s,
strict) credits inside 60, 120, 300 and 600 = 1,080 s and nothing between.

Wall times 60, 120, 300 and 600 add up to 1,080 s. Their quantiles interpolate between neighbours:
p50 is at position (4 - 1) x 0.5 = 1.5, halfway between 120 and 300: 210 s. p90 is at position
2.7, 300 + 0.7 x (600 - 300) = 510 s. The longest is 600 s.

Ranked by Hackatime's credit: S2 and S3 tie at 240 s and S2 starts first, then S1 (120 s), then S0
(60 s). With a limit of 3 the report keeps S2, S3 and S1.
"""

import json
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.durations.base import EngineParams
from heartline.report.build import build_report
from heartline.report.model import as_dict
from heartline.store.connect import connect

runner = CliRunner(env={"COLUMNS": "200"})


def epoch(clock):
    hour, minute, second = map(int, clock.split(":"))
    return datetime(2023, 11, 14, hour, minute, second, tzinfo=UTC).timestamp()


def beat(clock):
    entity = "/src/app.py"
    return {"time": epoch(clock), "entity": entity, "type": "file", "category": "coding"}


CLOCKS = [
    *["09:00:00", "09:00:30", "09:01:00"],
    *["10:00:00", "10:01:00", "10:02:00"],
    *["11:00:00", "11:02:30", "11:05:00"],
    *["12:00:00", "12:05:00", "12:10:00"],
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sessions")
    export = folder / "beats.json"
    export.write_text(json.dumps([beat(c) for c in CLOCKS]), encoding="utf-8")
    path = folder / "sessions.duckdb"
    result = runner.invoke(app, ["import", str(export), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def sessions_of(db, **options):
    with connect(db, read_only=True) as con:
        return as_dict(build_report(con, None, EngineParams(), **options))["sessions"]


def printed(db, *args):
    result = runner.invoke(app, ["sessions", *args, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def test_the_count_wall_time_and_quantiles_are_worked_out_by_hand(db):
    part = sessions_of(db)
    assert (part["threshold_s"], part["count"], part["wall_s"]) == (900.0, 4, 1080.0)
    assert part["length_s"] == {"p50": 210.0, "p90": 510.0, "max": 600.0}


def test_the_engines_totals_inside_and_between_sessions(db):
    engines = {e["engine"]: e for e in sessions_of(db)["engines"]}
    assert [(e["inside_s"], e["between_s"], e["total_s"]) for e in engines.values()] == [
        (660.0, 360.0, 1020.0),
        (1080.0, 0.0, 1080.0),
        (1080.0, 0.0, 1080.0),
    ]
    assert list(engines) == ["hackatime", "wakatime", "wakapi"]


def test_the_longest_are_ranked_by_hackatimes_credit_then_by_start(db):
    part = sessions_of(db)
    assert [(s["session"], s["wall_s"]) for s in part["longest"]] == [
        (2, 300.0),
        (3, 600.0),
        (1, 120.0),
        (0, 60.0),
    ]
    assert [s["credit"]["hackatime"]["credited_s"] for s in part["longest"]] == [
        240.0,
        240.0,
        120.0,
        60.0,
    ]


def test_the_limit_keeps_the_first_of_that_ranking(db):
    assert [s["session"] for s in sessions_of(db, limit=3)["longest"]] == [2, 3, 1]
    assert [s["session"] for s in sessions_of(db, limit=1)["longest"]] == [2]


def test_the_engines_and_each_kept_session_equal_the_sessions_command(db):
    part = sessions_of(db)
    command = printed(db)
    assert part["engines"] == command["engines"]
    by_number = {s["session"]: s for s in command["sessions"]}
    assert part["longest"] == [by_number[s["session"]] for s in part["longest"]]


def test_a_threshold_of_120_seconds_splits_more(db):
    part = sessions_of(db, threshold=120.0)
    command = printed(db, "--threshold", "120")
    assert part["threshold_s"] == 120.0
    assert part["count"] == len(command["sessions"])
    assert part["engines"] == command["engines"]
    # S0 (30 s gaps) and S1 (60 s gaps) stay whole, the 150 s and 300 s gaps split S2 and S3 into
    # one session per heartbeat: 1 + 1 + 3 + 3 = 8.
    assert part["count"] == 8


def test_a_window_with_no_heartbeat_has_no_sessions_and_no_quantiles(db):
    with connect(db, read_only=True) as con:
        params = EngineParams(window=(epoch("13:00:00"), epoch("14:00:00")))
        part = as_dict(build_report(con, None, params))["sessions"]
    assert (part["count"], part["wall_s"], part["length_s"], part["longest"]) == (0, 0, None, [])
