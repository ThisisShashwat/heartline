"""`heartline sessions` through the CLI, on the seven heartbeats of tests/sessions/test_metrics.py.

Three sessions at the default 900 s, starting 09:00:00, 09:31:40 and 11:46:40 UTC. The credit
numbers are worked out in that file's docstring and tests.
"""

import json

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "220"})

NINE = 1_699_952_400  # 09:00:00 UTC on 14 November 2023
# offset, project, language, is_write
ROWS = [
    (0, "a", "Python", True),
    (30, "a", "Python", False),
    (60, "a", "Python", True),
    (400, "b", "Go", False),
    (1900, "a", "Python", False),
    (2000, "a", "Python", False),
    (10_000, None, None, None),
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sessions")
    rows = [
        {
            key: value
            for key, value in {
                "time": NINE + at,
                "entity": f"/f{n}.py",
                "type": "file",
                "category": "coding",
                "project": project,
                "language": language,
                "is_write": is_write,
            }.items()
            if value is not None
        }
        for n, (at, project, language, is_write) in enumerate(ROWS)
    ]
    source = folder / "heartbeats.json"
    source.write_text(json.dumps(rows))
    path = folder / "sessions.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def sessions(db, *args):
    return runner.invoke(app, ["sessions", *args, "--db", str(db)])


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


def test_the_sessions_newest_first_with_the_credit_of_each_engine(db):
    result = sessions(db)
    assert result.exit_code == 0, result.output
    rows = table_rows(result.output)
    assert "subject me, a session ends after 900 s without a heartbeat" in result.output
    assert rows[0] == [
        "#",
        "start (UTC)",
        "wall s",
        "heartbeats",
        "hackatime s (ratio)",
        "wakatime s (ratio)",
        "wakapi s (ratio)",
        "writes",
        "project",
        "language",
    ]
    assert rows[1:4] == [
        [
            "2",
            "2023-11-14 11:46:40",
            "0.000",
            "1",
            "0.000 (-)",
            "0.000 (-)",
            "0.000 (-)",
            "-",
            "(none) 100%",
            "(none) 100%",
        ],
        [
            "1",
            "2023-11-14 09:31:40",
            "100.000",
            "2",
            "100.000 (1.00)",
            "100.000 (1.00)",
            "100.000 (1.00)",
            "0.00",
            "a 100%",
            "Python 100%",
        ],
        [
            "0",
            "2023-11-14 09:00:00",
            "400.000",
            "4",
            "180.000 (0.45)",
            "400.000 (1.00)",
            "400.000 (1.00)",
            "0.50",
            "a 75% +1",
            "Python 75% +1",
        ],
    ]


def test_each_engines_totals_split_into_inside_and_between(db):
    rows = table_rows(sessions(db).output)
    assert rows[4][0] == "engine"
    assert rows[5:8] == [
        ["hackatime (reference-sql)", "120", "280.000", "240.000", "520.000"],
        ["wakatime (documented)", "900", "500.000", "0.000", "500.000"],
        ["wakapi (reference-code)", "600", "500.000", "0.000", "500.000"],
    ]


def test_the_json_has_every_session_and_every_number(db):
    result = sessions(db, "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert (data["subject"], data["threshold_s"], data["tz"]) == ("me", 900.0, "UTC")
    assert [e["engine"] for e in data["engines"]] == ["hackatime", "wakatime", "wakapi"]
    assert data["engines"][0] == {
        "engine": "hackatime",
        "fidelity": "reference-sql",
        "timeout_s": 120.0,
        "inside_s": 280.0,
        "between_s": 240.0,
        "total_s": 520.0,
    }
    first, second, third = data["sessions"]
    assert (first["session"], first["start"], first["end"]) == (0, NINE, NINE + 400)
    assert first["write_ratio"] == 0.5
    assert first["credit"]["hackatime"] == {"credited_s": 180.0, "ratio": 0.45}
    assert first["projects"] == [
        {"value": "a", "heartbeats": 3, "share": 0.75},
        {"value": "b", "heartbeats": 1, "share": 0.25},
    ]
    assert second["credit"]["wakapi"] == {"credited_s": 100.0, "ratio": 1.0}
    assert third["write_ratio"] is None
    assert third["credit"]["hackatime"]["ratio"] is None
    assert third["languages"] == [{"value": None, "heartbeats": 1, "share": 1.0}]


def test_a_threshold_joins_sessions(db):
    # At 2,000 s the first two sessions are one of 2,000 s, 6 heartbeats, 400 s credited by
    # Hackatime (ratio 0.20).
    result = sessions(db, "--threshold", "2000", "--engine", "hackatime")
    rows = table_rows(result.output)
    assert "a session ends after 2000 s" in result.output
    assert rows[1][:5] == ["1", "2023-11-14 11:46:40", "0.000", "1", "0.000 (-)"]
    assert rows[2][:5] == ["0", "2023-11-14 09:00:00", "2000.000", "6", "400.000 (0.20)"]


def test_engines_can_be_chosen(db):
    result = sessions(db, "--engine", "wakatime", "--engine", "hackatime", "--json")
    data = json.loads(result.output)
    assert [e["engine"] for e in data["engines"]] == ["wakatime", "hackatime"]
    assert set(data["sessions"][0]["credit"]) == {"wakatime", "hackatime"}


def test_a_timeout_applies_to_every_engine(db):
    # The 340 s gap is past a timeout of 200 s: WakaTime and Wakapi drop it, Hackatime credits 200.
    data = json.loads(sessions(db, "--timeout", "200", "--json").output)
    assert {n: c["credited_s"] for n, c in data["sessions"][0]["credit"].items()} == {
        "hackatime": 30 + 30 + 200,
        "wakatime": 30 + 30,
        "wakapi": 30 + 30,
    }


def test_the_limit_keeps_the_newest_and_says_how_many_are_older(db):
    result = sessions(db, "--limit", "1")
    assert [row[0] for row in table_rows(result.output)[1:2]] == ["2"]
    assert len([r for r in table_rows(result.output) if r[0] in {"0", "1", "2"}]) == 1
    assert "2 older sessions, see --limit or --json." in result.output


def test_min_seconds_leaves_out_short_sessions_and_says_so(db):
    result = sessions(db, "--min-seconds", "50")
    assert [r[0] for r in table_rows(result.output) if r[0] in {"0", "1", "2"}] == ["1", "0"]
    assert "1 sessions with less than 50 s of wall time are not listed." in result.output
    data = json.loads(sessions(db, "--min-seconds", "50", "--json").output)
    assert [s["session"] for s in data["sessions"]] == [0, 1]


@pytest.mark.parametrize(
    "args", [["--since", "2024-01-01"], ["--min-seconds", "100000"]], ids=["window", "min-seconds"]
)
def test_no_session_to_list_is_one_line_and_not_a_table_of_cut_headers(db, args):
    """An empty `Listing` is drawn as Rich draws it, with a header cut to fit the window, which
    says nothing; at 80 columns that was `hear…` and `pro…` over no row."""
    result = sessions(db, *args)
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert "no sessions" in lines
    assert "…" not in result.stdout
    assert not any("wall s" in line and "start" in line for line in lines)


def test_times_are_shown_in_the_zone_and_a_date_is_read_in_it(db):
    # 15:00 in Kolkata is 09:30 UTC, so a window from there has the sessions at 09:31:40 and
    # 11:46:40 UTC, which Kolkata calls 15:01:40 and 17:16:40.
    result = sessions(db, "--tz", "Asia/Kolkata", "--since", "2023-11-14T15:00:00")
    starts = [row[1] for row in table_rows(result.output)[1:3]]
    assert starts == ["2023-11-14 17:16:40", "2023-11-14 15:01:40"]
    assert "start (Asia/Kolkata)" in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--engine", "nope"], "unknown engine 'nope'"),
        (["--tz", "Mars/Olympus"], "unknown time zone 'Mars/Olympus'"),
        (["--threshold", "0"], "the session threshold must be a positive number"),
        (["--scope", "nope"], "unknown scope 'nope'"),
        (["--subject", "you"], "no heartbeats for subject 'you'"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one(db, args, message):
    result = sessions(db, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output


def test_a_missing_database_says_to_import_first(tmp_path):
    result = runner.invoke(app, ["sessions", "--db", str(tmp_path / "none.duckdb")])
    assert result.exit_code == 1
    assert "no database at" in result.output
