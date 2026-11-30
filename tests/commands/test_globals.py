"""The options given before the command name, and the commands that take them.

`--db`, `--subject`, `--tz` and `--json` are declared once on the root and handed down as defaults
(commands/globals.py), so what is tested here is that they reach every command that has the option,
nested groups included, that the same option after the command name wins, and that a value on the
root beats `HEARTLINE_DB`.
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from commands.tree import COMMANDS
from heartline.cli import app
from heartline.store.connect import connect

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
ZONE = "Asia/Kolkata"

# Commands with no report to print as JSON: the ones that write print a summary, and `serve` runs
# until it is interrupted.
WRITERS = {
    "db init",
    "runs load",
    "transcripts predict",
    "features export",
    "serve",
    "privacy init",
    "privacy export",
    "synth",
    "detect fit",
    "detect explain",
    "schema",
    "demo build",
    "demo snapshot",
}
# The commands that never open a database of the user's: `verify` and `detect explain` read a file
# the user names, `synth` writes one, and `demo build` and `demo snapshot` make their own.
NO_DATABASE = {"verify", "synth", "detect explain", "schema", "demo build", "demo snapshot"}
FLAGS = {"db": "--db", "subject": "--subject", "tz": "--tz", "as_json": "--json"}

runner = CliRunner(env={"COLUMNS": "200"})


@pytest.fixture(scope="module")
def two_subjects(tmp_path_factory):
    """The synthetic day under `demo` and under `other`, so a command needs `--subject`."""
    path = tmp_path_factory.mktemp("globals") / "globals.duckdb"
    for subject in ("demo", "other"):
        args = ["import", str(DAY), "--subject", subject, "--db", str(path)]
        assert runner.invoke(app, args).exit_code == 0
    return path


class TestEveryCommandAcceptsThem:
    def test_the_walk_finds_the_leaves_and_the_groups_that_run_alone(self):
        assert {"durations", "durations compare", "runs", "runs validate", "import"} <= set(
            COMMANDS
        )
        assert "db" not in COMMANDS  # a group with no command of its own
        assert len(COMMANDS) >= 19

    def test_every_command_but_verify_takes_a_database(self):
        assert {name for name, params in COMMANDS.items() if "db" not in params} == NO_DATABASE

    def test_every_command_that_reports_takes_json(self):
        without = {name for name, params in COMMANDS.items() if "as_json" not in params}
        assert without == WRITERS

    @pytest.mark.parametrize("name", FLAGS)
    def test_the_option_is_spelled_the_same_everywhere(self, name):
        for words, params in COMMANDS.items():
            if name in params:
                assert params[name].opts == [FLAGS[name]], words

    def test_no_command_reads_the_environment_variable_itself(self):
        # The root reads HEARTLINE_DB, so that an option before the command beats it.
        for words, params in COMMANDS.items():
            if "db" in params:
                assert params["db"].envvar is None, words


def own_options(words: str, db: Path, subject: str, zone: str) -> list[str]:
    """`words` with each of the four options that the command has, after the command."""
    values = {"db": str(db), "subject": subject, "tz": zone, "as_json": None}
    args = words.split()
    for name, value in values.items():
        if name in COMMANDS[words]:
            args += [FLAGS[name], *([] if value is None else [value])]
    return args


REPORTS = [
    "durations",
    "durations compare hackatime wakapi",
    "days",
    "sessions",
    "breakdown --by project",
    "gaps",
    "flags",
    "cohort table",
    "cohort outliers",
    "cohort flags",
    "runs",
    "runs validate --observed demo --predicted other",
    "inspect stats",
    "inspect head",
    "inspect rejects",
    "db info",
]


def command_words(line: str) -> str:
    """The part of a line in REPORTS that names the command, the rest being its arguments."""
    return max((words for words in COMMANDS if line.startswith(words)), key=len)


class TestOnTheRootTheyReachTheCommand:
    @pytest.mark.parametrize("line", REPORTS)
    def test_before_the_command_is_the_same_as_after_it(self, two_subjects, line):
        words = command_words(line)
        extra = line[len(words) :].split()
        root = ["--db", str(two_subjects), "--subject", "demo", "--tz", ZONE, "--json"]
        before = [*root, *words.split(), *extra]
        after = [*own_options(words, two_subjects, "demo", ZONE), *extra]
        a, b = runner.invoke(app, before), runner.invoke(app, after)
        assert a.exit_code == b.exit_code == 0, (a.output, b.output)
        assert a.output == b.output
        json.loads(a.output)

    def test_the_zone_reaches_the_report(self, two_subjects):
        args = ["--db", str(two_subjects), "--subject", "demo", "--tz", ZONE, "--json"]
        for command in ("sessions", "durations"):
            report = json.loads(runner.invoke(app, [*args, command]).output)
            assert report["tz"] == ZONE, command

    def test_the_subject_reaches_the_report(self, two_subjects):
        db = ["--db", str(two_subjects)]
        refused = runner.invoke(app, [*db, "sessions"])
        assert refused.exit_code == 1
        assert "error:" in refused.output
        report = runner.invoke(app, [*db, "--subject", "other", "--json", "sessions"])
        assert json.loads(report.output)["subject"] == "other"

    def test_the_subject_labels_what_an_import_stores(self, tmp_path):
        db = tmp_path / "labelled.duckdb"
        result = runner.invoke(app, ["--subject", "alice", "import", str(DAY), "--db", str(db)])
        assert result.exit_code == 0, result.output
        with connect(db, read_only=True) as con:
            assert con.execute("SELECT DISTINCT subject FROM heartbeats").fetchall() == [("alice",)]

    def test_json_means_nothing_to_a_command_that_writes(self, tmp_path):
        result = runner.invoke(app, ["--json", "db", "init", "--db", str(tmp_path / "w.duckdb")])
        assert result.exit_code == 0, result.output
        assert result.output.startswith(str(tmp_path))


class TestWhichValueWins:
    @pytest.fixture
    def other(self, tmp_path):
        """A second database, with one subject that the first has not."""
        path = tmp_path / "other.duckdb"
        args = ["import", str(DAY), "--subject", "elsewhere", "--db", str(path)]
        assert runner.invoke(app, args).exit_code == 0
        return path

    def test_the_option_after_the_command_beats_the_root(self, two_subjects, other):
        # The root names a database that has no `elsewhere`; the command names one that has it.
        args = ["--db", str(two_subjects), "inspect", "stats", "--subject", "elsewhere", "--json"]
        own = runner.invoke(app, [*args, "--db", str(other)])
        assert json.loads(own.output)["rows"] > 0
        root_only = runner.invoke(app, args)
        assert json.loads(root_only.output)["rows"] == 0

    def test_the_root_beats_the_environment_variable(self, two_subjects, other):
        result = runner.invoke(
            app,
            ["--db", str(two_subjects), "--subject", "demo", "inspect", "stats", "--json"],
            env={"HEARTLINE_DB": str(other)},
        )
        assert json.loads(result.output)["rows"] > 0  # `demo` is only in the root's database

    def test_the_environment_variable_alone_still_names_the_database(self, other):
        result = runner.invoke(
            app, ["inspect", "stats", "--json"], env={"HEARTLINE_DB": str(other)}
        )
        assert json.loads(result.output)["rows"] > 0

    def test_the_environment_variable_reaches_a_nested_command(self, other):
        result = runner.invoke(
            app,
            ["durations", "compare", "hackatime", "wakapi", "--json"],
            env={"HEARTLINE_DB": str(other)},
        )
        assert result.exit_code == 0, result.output
        assert json.loads(result.output)["subject"] == "elsewhere"


def test_the_root_help_names_the_four_options_and_the_exit_codes():
    output = runner.invoke(app, ["--help"]).output
    for flag in FLAGS.values():
        assert flag in output
    assert "Exit status" in output
