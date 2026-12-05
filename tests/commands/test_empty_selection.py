"""A window or a scope that leaves no heartbeat is said on stderr, not left to a table of zeros.

A `--since` after the data (a mistyped year, a month with no work in it) gave `0.000` everywhere,
an empty table, and for `flags` the line `none with evidence`, which reads like a clean result.
"""

import json

import pytest
from typer.testing import CliRunner

from heartline.cli import app

runner = CliRunner()
NINE = 1_699_952_400  # 2023-11-14 09:00:00Z
AFTER = ["--since", "2023-11-15"]
WARNING = (
    "warning: subject demo has 5 heartbeats (2023-11-14 09:00:00Z to 2023-11-14 09:02:00Z) and "
    "none is in the window since 2023-11-15 00:00:00Z, so there is nothing to show."
)

# Each reads a window and a scope, and starts from a command that takes `--db` and `--subject`.
READING = [
    ["sessions"],
    ["gaps"],
    ["breakdown"],
    ["durations"],
    ["durations", "compare", "hackatime", "wakatime"],
    ["flags"],
]


def import_rows(folder, name, rows):
    source = folder / f"{name}.json"
    source.write_text(json.dumps(rows), encoding="utf-8")
    path = folder / f"{name}.duckdb"
    result = runner.invoke(app, ["import", str(source), "--subject", "demo", "--db", str(path)])
    assert result.exit_code == 0, result.output
    return path


def rows(count, category="coding"):
    return [
        {
            "time": NINE + 30 * n,
            "entity": "/src/app.py",
            "type": "file",
            "category": category,
            "project": "demo",
        }
        for n in range(count)
    ]


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return import_rows(tmp_path_factory.mktemp("window"), "five", rows(5))


@pytest.fixture(scope="module")
def browsing_db(tmp_path_factory):
    """Nothing in it is `coding`, so the scope `coding_only` selects none of it."""
    return import_rows(tmp_path_factory.mktemp("scope"), "browsing", rows(5, "browsing"))


def run(db, *args):
    return runner.invoke(app, [*args, "--db", str(db)])


@pytest.mark.parametrize("command", READING, ids=lambda command: " ".join(command))
class TestEveryReadingCommand:
    def test_a_window_after_the_data_is_one_warning_and_the_output_still_comes(self, db, command):
        result = run(db, *command, *AFTER)
        assert result.exit_code == 0, result.output
        assert result.stderr == WARNING + "\n"
        assert result.stdout.strip() != ""

    def test_a_window_with_heartbeats_in_it_is_quiet(self, db, command):
        result = run(db, *command, "--since", "2023-11-14", "--until", "2023-11-15")
        assert result.exit_code == 0, result.output
        assert result.stderr == ""

    def test_no_window_and_no_scope_is_quiet(self, db, command):
        assert run(db, *command).stderr == ""


@pytest.mark.parametrize("command", [["sessions"], ["flags"]])
def test_json_stays_json_on_stdout_with_the_warning_beside_it(db, command):
    result = run(db, *command, *AFTER, "--json")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["schema"]
    assert result.stderr == WARNING + "\n"


@pytest.mark.parametrize(
    ("options", "said"),
    [
        (["--until", "2023-11-14"], "in the window until 2023-11-14 00:00:00Z,"),
        (
            ["--since", "2023-11-15", "--until", "2023-11-16"],
            "in the window since 2023-11-15 00:00:00Z until 2023-11-16 00:00:00Z,",
        ),
        (["--since", "2023-11-15", "--tz", "Asia/Kolkata"], "in the window since 2023-11-14 18:30"),
        (["--since", "1e30"], "in the window since 1e+30,"),
        (["--since", "1e30", "--scope", "coding_only"], "since 1e+30 and the scope coding_only,"),
    ],
)
def test_it_says_which_window_was_asked_for(db, options, said):
    result = run(db, "gaps", *options)
    assert result.exit_code == 0, result.output
    assert said in result.stderr
    assert result.stderr.count("warning:") == 1


class TestAScope:
    def test_that_selects_nothing_is_said(self, browsing_db):
        result = run(browsing_db, "gaps", "--scope", "coding_only")
        assert result.exit_code == 0, result.output
        assert result.stderr == (
            "warning: subject demo has 5 heartbeats (2023-11-14 09:00:00Z to "
            "2023-11-14 09:02:00Z) and none is in the scope coding_only, so there is nothing to "
            "show.\n"
        )

    def test_that_selects_something_is_quiet(self, browsing_db):
        assert run(browsing_db, "gaps", "--scope", "no_ai_coding").stderr == ""

    def test_that_does_not_exist_is_the_engines_error_and_no_warning(self, db):
        result = run(db, "gaps", "--scope", "nothing")
        assert result.exit_code == 1
        assert "error: unknown scope 'nothing'" in result.stderr
        assert "warning" not in result.stderr


def test_one_heartbeat_is_named_by_its_time_alone(tmp_path):
    path = import_rows(tmp_path, "one", rows(1))
    result = run(path, "gaps", *AFTER)
    assert "has 1 heartbeat (2023-11-14 09:00:00Z) and none is in" in result.stderr


def test_a_subject_that_is_not_there_is_still_that_error(db):
    result = run(db, "gaps", *AFTER, "--subject", "nobody")
    assert result.exit_code == 1
    assert result.stderr == "error: no heartbeats for subject 'nobody' (found: demo)\n"


def test_report_says_it_and_still_writes_its_files(db, tmp_path):
    out = tmp_path / "report.md"
    result = run(db, "report", "--format", "md", "--out", str(out), *AFTER)
    assert result.exit_code == 0, result.output
    assert WARNING in result.stderr
    assert out.exists()


def test_the_report_of_every_subject_has_no_one_subject_to_warn_about(db, tmp_path):
    result = run(db, "report", "--all", "--format", "md", "--out", str(tmp_path / "all"), *AFTER)
    assert result.exit_code == 0, result.output
    assert "warning: subject" not in result.stderr


def test_features_export_says_it(db, tmp_path):
    out = tmp_path / "features.parquet"
    result = run(db, "features", "export", str(out), "--raw", *AFTER)
    assert WARNING in result.stderr
    assert result.exit_code == 0, result.output
