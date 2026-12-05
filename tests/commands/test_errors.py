"""What a user gets wrong is an `error:` line and an exit status, never a traceback.

A traceback shows up here as `result.exception` being something other than `SystemExit`, because
CliRunner keeps the exception a command did not handle.
"""

import subprocess
import sys
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.group import UserErrorGroup

DAY = Path(__file__).parents[2] / "docs" / "examples" / "synthetic-day.json"
TRANSCRIPTS = Path(__file__).parents[1] / "fixtures" / "claude-transcripts" / "projects"

runner = CliRunner()


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("errors") / "errors.duckdb"
    assert runner.invoke(app, ["import", str(DAY), "--subject", "demo", "--db", str(path)])
    return path


def fails_with(result, *words, status=1):
    """The command stopped with an error line that has `words` in it, and no traceback."""
    assert isinstance(result.exception, SystemExit), repr(result.exception)
    assert result.exit_code == status, result.output
    for word in words:
        assert word in result.output


COMMANDS = [
    ["durations"],
    ["inspect", "stats"],
    ["db", "info"],
    ["db", "init"],
    ["import", str(DAY)],
    ["runs", "load", str(DAY)],
]


class TestADatabaseThatCannotBeOpened:
    @pytest.fixture
    def text_file(self, tmp_path):
        path = tmp_path / "notes.duckdb"
        path.write_text("this is not a database\n", encoding="utf-8")
        return path

    @pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command[:2]))
    def test_a_file_that_is_not_duckdb(self, text_file, command):
        result = runner.invoke(app, [*command, "--db", str(text_file)])
        fails_with(result, "error: cannot open", str(text_file))

    @pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command[:2]))
    def test_a_folder(self, tmp_path, command):
        result = runner.invoke(app, [*command, "--db", str(tmp_path)])
        fails_with(result, "error: cannot open")

    def test_a_path_that_cannot_be_created(self, tmp_path):
        missing = tmp_path / "no" / "such" / "folder" / "x.duckdb"
        result = runner.invoke(app, ["db", "init", "--db", str(missing)])
        fails_with(result, "error: cannot open", str(missing), "its folder does not exist")
        assert "create it first" in result.output
        assert not missing.parent.exists()

    def test_a_relative_path_is_named_as_it_was_typed(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        typed = Path("data") / "hl.duckdb"
        result = runner.invoke(app, ["import", str(DAY), "--db", str(typed)])
        fails_with(result, f"error: cannot open {typed}: its folder does not exist")
        assert not (tmp_path / "data").exists()

    @pytest.fixture
    def held(self, tmp_path):
        """A database that another process has open for writing, as `import` leaves it while it
        runs. It is a process of its own: DuckDB lets one process open a file more than once."""
        path = tmp_path / "held.duckdb"
        script = (
            "import duckdb, sys, time\n"
            "con = duckdb.connect(sys.argv[1])\n"
            "print('ready', flush=True)\n"
            "time.sleep(120)\n"
        )
        holder = subprocess.Popen(
            [sys.executable, "-c", script, str(path)], stdout=subprocess.PIPE, text=True
        )
        try:
            assert holder.stdout.readline().strip() == "ready"
            yield path
        finally:
            holder.kill()
            holder.wait()

    @pytest.mark.parametrize("command", COMMANDS, ids=lambda command: " ".join(command[:2]))
    def test_a_database_that_another_process_holds_says_what_to_do(self, held, command):
        result = runner.invoke(app, [*command, "--db", str(held)])
        fails_with(result, "error: cannot open", str(held))
        assert "Another process has it open" in result.output
        assert "heartline serve" in result.output
        assert len(result.output.strip().splitlines()) == 1

    def test_the_message_is_one_line(self, tmp_path):
        result = runner.invoke(app, ["inspect", "stats", "--db", str(tmp_path)])
        assert len(result.output.strip().splitlines()) == 1

    def test_a_database_that_does_not_exist_is_said_so(self, tmp_path):
        result = runner.invoke(app, ["durations", "--db", str(tmp_path / "none.duckdb")])
        fails_with(result, "no database at", "heartline import")

    def test_a_duckdb_file_that_is_not_heartlines(self, tmp_path):
        foreign = tmp_path / "foreign.duckdb"
        import duckdb

        duckdb.connect(str(foreign)).close()
        fails_with(
            runner.invoke(app, ["inspect", "stats", "--db", str(foreign)]),
            "is not a heartline database",
        )


# Every command that takes a time zone, with the arguments it needs besides.
ZONE_COMMANDS = [
    ["durations"],
    ["durations", "compare", "hackatime", "wakapi"],
    ["days"],
    ["sessions"],
    ["breakdown", "--by", "project"],
    ["gaps"],
    ["flags"],
    ["cohort", "table"],
    ["cohort", "outliers"],
    ["cohort", "flags"],
    ["features", "export", "out.parquet"],
    ["runs"],
    ["runs", "validate", "--observed", "demo", "--predicted", "demo"],
    ["transcripts", "predict", str(TRANSCRIPTS), "--subject", "predicted"],
]


class TestAValueThePageRefuses:
    @pytest.mark.parametrize("command", ZONE_COMMANDS, ids=lambda command: " ".join(command[:2]))
    def test_an_unknown_time_zone(self, db, command):
        result = runner.invoke(app, [*command, "--tz", "Nowhere/Land", "--db", str(db)])
        fails_with(result, "error:", "Nowhere/Land")

    @pytest.mark.parametrize("command", ZONE_COMMANDS, ids=lambda command: " ".join(command[:2]))
    def test_the_same_through_the_root_option(self, db, command):
        result = runner.invoke(app, ["--tz", "Nowhere/Land", "--db", str(db), *command])
        fails_with(result, "error:", "Nowhere/Land")

    @pytest.mark.parametrize(
        "command",
        [
            ["durations"],
            ["durations", "compare", "hackatime", "nope"],
            ["sessions"],
            ["breakdown", "--by", "project"],
            ["gaps"],
        ],
        ids=lambda command: " ".join(command[:2]),
    )
    def test_an_unknown_engine(self, db, command):
        if command[:2] == ["durations", "compare"]:
            args = command
        else:
            args = [*command, "--engine", "nope"]
        fails_with(runner.invoke(app, [*args, "--db", str(db)]), "error:", "nope")

    def test_an_unknown_scope(self, db):
        result = runner.invoke(app, ["durations", "--scope", "nope", "--db", str(db)])
        fails_with(result, "error:", "nope")

    def test_an_unknown_subject(self, db):
        result = runner.invoke(app, ["sessions", "--subject", "nobody", "--db", str(db)])
        fails_with(result, "error:", "nobody")

    def test_an_unknown_flag(self, db):
        result = runner.invoke(app, ["flags", "--flag", "nope", "--db", str(db)])
        fails_with(result, "error:", "nope")

    def test_two_output_formats_at_once(self, db):
        result = runner.invoke(app, ["flags", "--json", "--markdown", "--db", str(db)])
        fails_with(result, "error:", "--json", "--markdown")

    def test_an_os_error_from_below_a_real_command(self, db, monkeypatch):
        # No test can make the operating system refuse a read on every platform, so the layer
        # under `sessions` refuses it.
        def refused(*args, **kwargs):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr("heartline.commands.sessions.build_session_report", refused)
        result = runner.invoke(app, ["sessions", "--db", str(db)])
        fails_with(result, "error:", "Permission denied")

    def test_an_unreadable_file_for_verify(self, tmp_path):
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        fails_with(runner.invoke(app, ["verify", str(broken)]), "error:")


class TestACommandLineThatCannotBeRead:
    """Exit status 2 and Click's usage message, not an `error:` line."""

    @pytest.mark.parametrize(
        "args",
        [
            ["durations", "--nope"],
            ["sessions", "--since", "yesterday"],
            ["sessions", "--limit", "0"],
            ["import"],
            ["verify", "missing.json"],
            ["nosuchcommand"],
            ["breakdown", "--limit", "0"],
        ],
        ids=lambda args: " ".join(args),
    )
    def test_usage_errors_exit_with_two(self, db, args):
        result = runner.invoke(app, [*args, "--db", str(db)] if args[0] != "import" else args)
        assert result.exit_code == 2, result.output
        assert isinstance(result.exception, SystemExit)

    def test_a_bad_date_names_the_option(self, db):
        result = runner.invoke(app, ["sessions", "--since", "yesterday", "--db", str(db)])
        assert "--since" in result.output

    def test_a_bad_date_shows_the_forms_that_are_read(self, db):
        """`05/01/2024` is a day first or a month first, and heartline reads neither: the message
        gives an example of each form it does read."""
        result = runner.invoke(app, ["sessions", "--since", "05/01/2024", "--db", str(db)])
        assert result.exit_code == 2
        text = " ".join(result.output.replace("│", " ").split())
        assert (
            "'05/01/2024' is not a date (2024-01-05), an ISO 8601 time (2024-01-05T09:30)" in text
        )
        assert "or epoch seconds" in text


class TestTheGroupThatCatchesThem:
    """`UserErrorGroup` on its own, with a command that raises what it is told to."""

    @pytest.fixture
    def raising(self):
        toy = typer.Typer(cls=UserErrorGroup)

        @toy.command()
        def boom(kind: str) -> None:
            raise {"value": ValueError, "os": FileNotFoundError, "bug": RuntimeError}[kind](
                f"{kind} went wrong"
            )

        @toy.command()
        def fine() -> None:
            typer.echo("fine")

        return toy

    def test_a_value_error_is_an_error_line(self, raising):
        fails_with(runner.invoke(raising, ["boom", "value"]), "error: value went wrong")

    def test_an_os_error_is_an_error_line(self, raising):
        fails_with(runner.invoke(raising, ["boom", "os"]), "error: os went wrong")

    def test_anything_else_keeps_its_traceback(self, raising):
        result = runner.invoke(raising, ["boom", "bug"])
        assert isinstance(result.exception, RuntimeError)

    def test_a_command_that_works_is_not_touched(self, raising):
        result = runner.invoke(raising, ["fine"])
        assert result.exit_code == 0
        assert result.output == "fine\n"
