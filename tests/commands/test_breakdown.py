"""`heartline breakdown` through the CLI.

Five heartbeats: project a at 0, b at 10, a at 20, b at 30, a at 40 s, with languages and editors
that differ from the project so each column has its own split. The chain's gaps are all 10 s, so
Hackatime's total is 40 s. Grouped (R2), a earns 20 + 20 and b 20 (60 s, 20 s more than the total);
owned, a earns the gaps into its heartbeats at 20 and 40 (20 s) and b those at 10 and 30 (20 s).
"""

import json
import re

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner(env={"COLUMNS": "200"})

NINE = 1_699_952_400
ROWS = [
    (0, "a", "Python", "vim"),
    (10, "b", "Python", "vim"),
    (20, "a", "Go", "code"),
    (30, "b", "Go", "code"),
    (40, "a", None, None),
]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("breakdown")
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
                "user_agent": f"wakatime/2.0.0 (linux-x86_64) go1.21 {editor}/1.0"
                if editor
                else None,
            }.items()
            if value is not None
        }
        for n, (at, project, language, editor) in enumerate(ROWS)
    ]
    source = folder / "heartbeats.json"
    source.write_text(json.dumps(rows))
    path = folder / "breakdown.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def breakdown(db, *args):
    return runner.invoke(app, ["breakdown", *args, "--db", str(db)])


def cells(line):
    return [cell.strip() for cell in line.strip("│ ").split("│")]


def table_rows(output):
    return [cells(line) for line in output.splitlines() if line.startswith("│")]


def test_grouped_is_the_engines_own_split_and_says_what_it_lost(db):
    result = breakdown(db, "--by", "project")
    assert result.exit_code == 0, result.output
    assert "hackatime (reference-sql), timeout 120 s, subject me" in result.output
    assert "credited time by project, attribution group" in result.output
    assert table_rows(result.output) == [
        ["project", "heartbeats", "credited s", "server s", "share"],
        ["a", "3", "40.000", "40", "100.0%"],
        ["b", "2", "20.000", "20", "50.0%"],
    ]
    assert "The rows add up to 60.000 s against 40.000 s ungrouped: 20.000 s more." in result.output
    assert "A group's gap can span the heartbeats of another group." in result.output


def test_owner_adds_up_to_the_total(db):
    result = breakdown(db, "--by", "project", "--attribution", "owner")
    assert "attribution owner" in result.output
    assert table_rows(result.output) == [
        ["project", "heartbeats", "credited s", "server s", "share"],
        ["a", "3", "20.000", "20", "50.0%"],
        ["b", "2", "20.000", "20", "50.0%"],
    ]
    assert "The rows add up to the total, 40.000 s." in result.output
    assert "Each gap goes to the heartbeat the engine gives it to" in result.output
    assert "heartbeats is how many heartbeats carry the value." in result.output


def test_a_heartbeat_with_no_value_is_shown_as_none(db):
    # The last heartbeat has no language. Grouped, the none group has one heartbeat and no gap
    # of its own. Owned, the gap into it (10 s) is its.
    owned = table_rows(breakdown(db, "--by", "language", "--attribution", "owner").output)
    assert ["(none)", "1", "10.000", "10", "25.0%"] in owned
    grouped = table_rows(breakdown(db, "--by", "language").output)
    assert ["(none)", "1", "0.000", "0", "0.0%"] in grouped


def test_the_loss_line_when_a_split_loses_time(db):
    # Language: Python at 0 and 10 (gap 10), Go at 20 and 30 (gap 10), none at 40: 20 s against 40.
    result = breakdown(db, "--by", "language")
    assert "The rows add up to 20.000 s against 40.000 s ungrouped: 20.000 s (50.0%) lost." in (
        result.output
    )
    assert "A gap that crosses groups belongs to no group." in result.output


def test_json_has_every_row_and_the_totals(db):
    data = json.loads(breakdown(db, "--by", "project", "--json").output)
    assert (data["subject"], data["engine"], data["by"], data["attribution"]) == (
        "me",
        "hackatime",
        "project",
        "group",
    )
    assert (data["total_s"], data["grouped_s"], data["lost_s"]) == (40.0, 60.0, -20.0)
    assert data["rows"] == [
        {"value": "a", "heartbeats": 3, "credited_s": 40.0, "server_s": 40, "share": 1.0},
        {"value": "b", "heartbeats": 2, "credited_s": 20.0, "server_s": 20, "share": 0.5},
    ]
    assert data["attributions"] == ["group", "owner"]


def test_every_column_on_offer_works(db):
    for by in ("project", "language", "category", "editor", "operating_system", "machine"):
        assert breakdown(db, "--by", by).exit_code == 0


def test_the_limit_hides_rows_and_says_how_many(db):
    result = breakdown(db, "--by", "project", "--limit", "1")
    assert [row[0] for row in table_rows(result.output)] == ["project", "a"]
    assert "1 more rows, see --limit or --json." in result.output


def test_another_engine_and_a_timeout(db):
    # With a timeout of 5 s Hackatime caps each 10 s gap at 5, WakaTime drops it.
    capped = json.loads(breakdown(db, "--by", "project", "--timeout", "5", "--json").output)
    assert capped["total_s"] == 20.0
    dropped = json.loads(
        breakdown(db, "--by", "project", "--engine", "wakatime", "--timeout", "5", "--json").output
    )
    assert (dropped["engine"], dropped["total_s"]) == ("wakatime", 0.0)


def test_the_window_is_read_in_the_zone(db):
    # 14 November 2023 in Kolkata starts at 18:30 UTC the day before, so a window that starts at
    # 09:00:20 UTC (14:30:20 Kolkata) keeps the heartbeats at 20, 30 and 40 s: two gaps of 10 s.
    result = breakdown(
        db, "--by", "project", "--tz", "Asia/Kolkata", "--since", "2023-11-14T14:30:20", "--json"
    )
    assert json.loads(result.output)["total_s"] == 20.0


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--by", "entity"], "cannot break down by 'entity'"),
        (["--by", "project", "--attribution", "nope"], "unknown attribution 'nope'"),
        (["--by", "project", "--engine", "nope"], "unknown engine 'nope'"),
        (["--by", "project", "--scope", "nope"], "unknown scope 'nope'"),
        (["--by", "project", "--subject", "you"], "no heartbeats for subject 'you'"),
    ],
)
def test_a_wrong_choice_is_a_plain_error_with_status_one(db, args, message):
    result = breakdown(db, *args)
    assert result.exit_code == 1
    assert f"error: {message}" in result.output


def test_without_by_it_splits_by_project(db):
    plain = breakdown(db)
    assert plain.exit_code == 0, plain.output
    assert plain.output == breakdown(db, "--by", "project").output
    assert "credited time by project" in plain.output


def test_the_help_says_project_is_the_default_of_by():
    result = runner.invoke(app, ["breakdown", "--help"])
    assert re.search(r"--by\b.*?\[default: project\]", result.output, re.DOTALL)
