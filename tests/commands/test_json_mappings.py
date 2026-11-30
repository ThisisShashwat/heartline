"""The library functions that turn a report into JSON give what the commands print (T069a).

They used to be private functions of the commands. A reviewer's report (`heartline.report`) sits
below the commands and needs the same mappings, so each lives next to the type it maps and the
command prints it. Each test builds the report through the library, maps it, and compares with the
`--json` of the command on the same data: the synthetic day of docs/examples.
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.options import instant
from heartline.durations.base import EngineParams
from heartline.durations.compare import comparison_dict
from heartline.durations.report import as_dict as durations_dict
from heartline.durations.report import build_comparison, build_report
from heartline.sessions.breakdown import as_dict as breakdown_dict
from heartline.sessions.breakdown import build_breakdown
from heartline.sessions.days import as_dict as days_dict
from heartline.sessions.days import build_streak
from heartline.sessions.gaps import as_dict as gaps_dict
from heartline.sessions.gaps import build_gap_report
from heartline.sessions.metrics import as_dict as sessions_dict
from heartline.sessions.metrics import build_session_report
from heartline.store.connect import connect
from heartline.store.queries import stats, stats_dict
from jsondoc import unwrap

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"

runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("mappings") / "day.duckdb"
    result = runner.invoke(app, ["import", str(DAY), "--subject", "me", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def printed(db, *args) -> dict:
    result = runner.invoke(app, [*args, "--json", "--db", str(db)])
    assert result.exit_code == 0, result.output
    return unwrap(result.output)


def mapped(value: dict) -> dict:
    """As JSON would carry it: tuples are lists and keys are text."""
    return json.loads(json.dumps(value))


@pytest.mark.parametrize("group_by", [(), ("project",), ("category", "project")])
def test_durations_as_dict_is_what_the_command_prints(db, group_by):
    args = ["durations", "--engine", "hackatime"]
    for column in group_by:
        args += ["--group-by", column]
    with connect(db, read_only=True) as con:
        report = build_report(con, None, "hackatime", EngineParams(group_by=group_by))
    assert mapped(durations_dict(report)) == printed(db, *args)


def test_the_comparison_dict_is_what_compare_prints(db):
    with connect(db, read_only=True) as con:
        subject, comparison = build_comparison(con, None, "hackatime", "wakatime", EngineParams())
    assert mapped(comparison_dict(subject, comparison)) == printed(
        db, "durations", "compare", "hackatime", "wakatime"
    )


@pytest.mark.parametrize(("threshold", "min_seconds"), [(900, 0), (120, 0), (120, 60)])
def test_sessions_as_dict_is_what_the_command_prints(db, threshold, min_seconds):
    with connect(db, read_only=True) as con:
        report = build_session_report(con, None, None, EngineParams(), threshold)
    kept = [s for s in report.sessions if s.wall_s >= min_seconds]
    command = printed(
        db, "sessions", "--threshold", str(threshold), "--min-seconds", str(min_seconds)
    )
    assert mapped(sessions_dict(report, kept, "UTC")) == command
    assert len(kept) == len(command["sessions"])


@pytest.mark.parametrize("attribution", ["group", "owner"])
@pytest.mark.parametrize("by", ["project", "category"])
def test_breakdown_as_dict_is_what_the_command_prints(db, by, attribution):
    with connect(db, read_only=True) as con:
        result = build_breakdown(con, None, "hackatime", by, attribution, EngineParams())
    command = printed(db, "breakdown", "--by", by, "--attribution", attribution)
    assert mapped(breakdown_dict(result)) == command
    assert command["attributions"] == ["group", "owner"]


@pytest.mark.parametrize("as_of", ["2023-11-14", "2023-11-15T12:00:00"])
def test_days_as_dict_is_what_the_command_prints(db, as_of):
    moment = instant(as_of)
    with connect(db, read_only=True) as con:
        streak = build_streak(con, None, "UTC", as_of=moment)
    assert mapped(days_dict(streak)) == printed(db, "days", "--as-of", as_of)


def test_stats_dict_is_what_inspect_stats_prints(db):
    with connect(db, read_only=True) as con:
        result = stats(con)
    command = printed(db, "inspect", "stats")
    assert mapped(stats_dict(result)) == command
    assert command["rows"] > 0


@pytest.mark.parametrize("top", [1, 10])
def test_gaps_as_dict_is_what_the_command_prints(db, top):
    with connect(db, read_only=True) as con:
        report = build_gap_report(con, None, None, EngineParams(), top)
    assert mapped(gaps_dict(report)) == printed(db, "gaps", "--top", str(top))
