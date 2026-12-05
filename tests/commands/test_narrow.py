"""The quickstart's commands at 80 columns print every value they print in a wide window (T128).

At 80 columns, the default of macOS Terminal and most Linux terminals and what Rich uses for a
pipe, `sessions` printed `2024…` for a time, `durations compare` cut the numbers of its columns and
`gaps` and `inspect head` cut project names and paths. A wide table is the oracle: every word in it
is in the narrow output too, and no word of the narrow output ends in an ellipsis.
"""

import re
from itertools import pairwise

import pytest
from typer.testing import CliRunner

from heartline.cli import app
from heartline.commands.render import note

NARROW = CliRunner(env={"COLUMNS": "80"})
WIDE = CliRunner(env={"COLUMNS": "400"})
BOX = re.compile(r"[│┌┐└┘├┤┬┴┼─|+\-]{2,}|│|\|")

COMMANDS = {
    "sessions": ["sessions", "--limit", "5"],
    "compare": ["durations", "compare", "hackatime", "wakatime"],
    "gaps": ["gaps", "--top", "3"],
    "inspect head": ["inspect", "head", "--limit", "3"],
}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    folder = tmp_path_factory.mktemp("narrow")
    export, path = folder / "demo.json", folder / "demo.duckdb"
    assert NARROW.invoke(app, ["synth", "--out", str(export), "--days", "14"]).exit_code == 0
    done = NARROW.invoke(app, ["import", str(export), "--subject", "demo", "--db", str(path)])
    assert done.exit_code == 0, done.output
    return path


def words(output: str) -> set[str]:
    """What an output says: its words, with the box a table is drawn in taken away."""
    return set(BOX.sub(" ", output).split())


def run(runner, db, command):
    result = runner.invoke(app, [*COMMANDS[command], "--db", str(db)])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.mark.parametrize("command", COMMANDS)
def test_nothing_is_cut(db, command):
    assert "…" not in run(NARROW, db, command)


@pytest.mark.parametrize("command", COMMANDS)
def test_every_word_of_the_wide_output_is_in_the_narrow_one(db, command):
    assert words(run(WIDE, db, command)) <= words(run(NARROW, db, command))


@pytest.mark.parametrize("command", COMMANDS)
def test_a_wide_window_still_draws_the_table(db, command):
    assert "┌" in run(WIDE, db, command)


# The commands whose notes come after the last table (T129).
NOTES = {
    "sessions": ["sessions", "--limit", "2"],
    "gaps": ["gaps", "--top", "2"],
    "days": ["days", "--limit", "2"],
    "durations": ["durations", "--group-by", "project"],
    "breakdown": ["breakdown", "--by", "project"],
}
LINE_LIMIT = 100  # NOTE_WIDTH: the widest line of a note


def notes_of(runner, db, command) -> list[str]:
    """The lines after the last table of the command's output."""
    result = runner.invoke(app, [*NOTES[command], "--db", str(db)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    last = max(n for n, line in enumerate(lines) if line.startswith("└"))
    return lines[last + 1 :]


@pytest.mark.parametrize("command", NOTES)
def test_a_line_of_a_note_that_does_not_end_a_sentence_is_full(db, command):
    """A note the source broke into lines of its own broke again in a narrow window, in the middle
    of a sentence: `credits less than` and, on the next line, `all of.` (T129). A line wrapped for
    the window is full, so the first word of the next line would not have fitted on it. Read at a
    window wide enough to draw every table, where the only breaks are the ones the source made."""
    notes = notes_of(WIDE, db, command)
    assert notes
    for line, after in pairwise(notes):
        assert not line.endswith(" "), line
        if not line.endswith("."):
            assert len(line) + 1 + len(after.split()[0]) > LINE_LIMIT, (line, after)


TINY = CliRunner(env={"COLUMNS": "40"})
FORMATS = (
    "hackatime-api, hackatime-export, heartline-export, synthetic, wakatime-cli-json, wakatime-dump"
)


def test_an_error_of_import_is_one_line_in_a_window_of_40_columns(db, tmp_path):
    """Rich wrapped it at the window and left a space at the end of the line (T130), so a script
    that reads stderr saw two lines for one error."""
    unreadable = tmp_path / "notes.txt"
    unreadable.write_text("not heartbeats\n")
    result = TINY.invoke(app, ["import", str(unreadable), "--subject", "x", "--db", str(db)])
    assert result.exit_code == 1
    assert result.stderr == (
        f"error: notes.txt: cannot tell the format, pass --format with one of: {FORMATS}\n"
    )


PROFILES = ("human", "autonomous", "prompted")


@pytest.fixture(scope="module")
def mixed(tmp_path_factory):
    """Three subjects of the three profiles: the autonomous ones have evidence for the flags."""
    folder = tmp_path_factory.mktemp("mixed")
    for profile in PROFILES:
        made = ["synth", "--out", str(folder / f"{profile}.json"), "--profile", profile]
        assert NARROW.invoke(app, [*made, "--days", "14"]).exit_code == 0
        imported = ["import", str(folder / f"{profile}.json"), "--subject", profile]
        assert NARROW.invoke(app, [*imported, "--db", str(folder / "mixed.duckdb")]).exit_code == 0
    return folder


SPOKEN = {
    "compare": ["durations", "compare", "hackatime", "wakatime", "--subject", "autonomous"],
    "durations": ["durations", "--group-by", "project", "--subject", "human"],
    "sessions": ["sessions", "--limit", "3", "--subject", "human"],
    "gaps": ["gaps", "--top", "3", "--subject", "human"],
    "days": ["days", "--subject", "human"],
    "breakdown": ["breakdown", "--by", "project", "--subject", "human"],
    "flags with evidence": ["flags", "--subject", "autonomous"],
    "flags of a prompted subject": ["flags", "--subject", "prompted"],
    "inspect stats": ["inspect", "stats", "--subject", "human"],
    "inspect head": ["inspect", "head", "--limit", "3", "--subject", "human"],
    "cohort table": ["cohort", "table"],
    "cohort outliers": ["cohort", "outliers"],
    "cohort flags": ["cohort", "flags"],
}


@pytest.mark.parametrize("columns", [40, 80, 129])
@pytest.mark.parametrize("command", SPOKEN)
def test_no_line_of_a_command_ends_in_a_space(mixed, command, columns):
    """Rich wrapped a heading at a space and kept the space, and padded a table's title to the
    table's width (T136): somebody who copies the output carries the spaces along."""
    runner = CliRunner(env={"COLUMNS": str(columns)})
    result = runner.invoke(app, [*SPOKEN[command], "--db", str(mixed / "mixed.duckdb")])
    assert result.exit_code == 0, result.output
    spaced = [line for line in result.output.splitlines() if line != line.rstrip()]
    assert spaced == []


@pytest.mark.parametrize("columns", [40, 80, 129])
def test_no_line_of_import_or_verify_ends_in_a_space(mixed, columns):
    runner = CliRunner(env={"COLUMNS": str(columns)})
    export = str(mixed / "human.json")
    imported = runner.invoke(app, ["import", export, "--db", str(mixed / "again.duckdb")])
    assert imported.exit_code == 0, imported.output
    verified = runner.invoke(app, ["verify", export])
    for output in (imported.output, verified.output):
        assert [line for line in output.splitlines() if line != line.rstrip()] == []


RANGE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ to \d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ")


def test_the_time_range_of_import_is_one_line_at_80_columns(tmp_path):
    """It was a column of five lines (`2024-01-01`, `08:36:33Z`, `to`, ...) at 80 columns (T133)."""
    export = tmp_path / "demo.json"
    assert NARROW.invoke(app, ["synth", "--out", str(export), "--days", "3"]).exit_code == 0
    db = str(tmp_path / "demo.duckdb")
    result = NARROW.invoke(app, ["import", str(export), "--subject", "demo", "--db", db])
    assert result.exit_code == 0, result.output
    assert RANGE.search(result.output)
    assert "time range (UTC)  2024-" in result.output  # the table gave way to a block


def test_a_warning_of_import_is_one_line_in_a_window_of_40_columns(tmp_path):
    export = tmp_path / "short.json"
    export.write_text(
        '{"export_info": {"total_heartbeats": 5}, "heartbeats": ['
        '{"time": "2024-01-01T00:00:00+00:00", "entity": "a.py", "type": "file",'
        ' "category": "coding", "project": "p"}]}'
    )
    db = str(tmp_path / "x.duckdb")
    result = TINY.invoke(app, ["import", str(export), "--subject", "x", "--db", db])
    warnings = [line for line in result.stderr.splitlines() if line.startswith("warning:")]
    assert len(warnings) == 1
    assert result.stderr.splitlines() == warnings
    assert all(line == line.rstrip() for line in warnings)


SENTENCE = (
    "short of full: gaps it credits less than all of the gaps in a session, and lost s is what "
    "those gaps are short by (see --limit or --json for the rest of them) before the end."
)


def wrapped(capsys, monkeypatch, columns, text=SENTENCE):
    monkeypatch.setenv("COLUMNS", str(columns))
    note(text)
    return capsys.readouterr().out.splitlines()


@pytest.mark.parametrize("columns", [40, 60, 80, 129])
def test_a_note_wraps_at_the_window_and_leaves_no_space_behind(capsys, monkeypatch, columns):
    lines = wrapped(capsys, monkeypatch, columns)
    assert max(len(line) for line in lines) <= min(columns, 100)
    assert all(line == line.rstrip() for line in lines)
    assert " ".join(" ".join(lines).split()) == SENTENCE


def test_a_note_in_a_wide_window_is_at_most_a_hundred_wide(capsys, monkeypatch):
    lines = wrapped(capsys, monkeypatch, 400)
    assert len(lines) > 1
    assert max(len(line) for line in lines) <= 100


def test_a_note_is_not_broken_at_the_hyphens_of_an_option(capsys, monkeypatch):
    lines = wrapped(capsys, monkeypatch, 30, "see --limit or --json for all of the rows.")
    assert "--limit" in " ".join(lines).split()
    assert "--json" in " ".join(lines).split()


def test_a_word_longer_than_the_window_is_kept_whole(capsys, monkeypatch):
    path = "/home/synthetic/synthetic-web/src/billing/a_file_name_longer_than_the_window.py"
    lines = wrapped(capsys, monkeypatch, 30, f"opened {path} first")
    assert path in "".join(lines)
